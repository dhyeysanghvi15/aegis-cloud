#!/usr/bin/env bash
# Exercise the same producer, consumer and PostgreSQL paths used by the stack.
set -euo pipefail
cd "$(dirname "$0")/.."
compose() { docker compose "$@"; }
tmp=$(mktemp -d)
paused=0
cleanup() {
    if (( paused )); then compose unpause worker || true; fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

count_receipts() {
    compose exec -T postgres psql -U aegis -d aegis -At -v ON_ERROR_STOP=1 \
        -c "SELECT count(*) FROM ledger_receipts WHERE topic='aegis-charges'"
}
publish() {
    compose run --rm --no-deps -T collector < "$tmp/charges.ndjson"
}
verify() {
    compose exec -T worker python -m aegis.worker verify --passes "$1" < "$tmp/charges.ndjson"
}
caught_up() {
    # An empty group and the Kafka '-' sentinel must never count as lag zero.
    compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh \
        --bootstrap-server kafka:9092 --describe --group aegis-ledger |
        awk '$2=="aegis-charges" && $3~/^[012]$/ && $4~/^[0-9]+$/ &&
             $5~/^[0-9]+$/ && $4 == $5 && $6=="0" {seen[$3]=1}
             END {exit !(seen[0] && seen[1] && seen[2])}'
}
wait_for_pass() {
    local target=$((35244 * $1)) observed=0
    for _ in {1..90}; do
        observed=$(count_receipts)
        if (( observed == target )) && caught_up; then
            verify "$1"
            return 0
        fi
        if (( observed > target )); then break; fi
        sleep 1
    done
    echo "Expected $target receipts and zero lag on all partitions, saw $observed receipts" >&2
    compose logs --tail 30 worker >&2
    return 1
}

compose up -d --build --wait worker
compose build collector
compose exec -T worker sh -ec \
    'python -m aegis.cli generate --out /tmp/aegis.ndjson && cat /tmp/aegis.ndjson' > "$tmp/charges.ndjson"
[[ $(wc -l < "$tmp/charges.ndjson") -eq 35244 ]]
previous=$(count_receipts)
passes=$((previous / 35244))
if (( previous % 35244 )); then
    echo "Found an incomplete or unrelated run. Use a new Compose project." >&2
    exit 1
fi
if (( passes )); then verify "$passes"; fi

echo "Pausing ingestion and publishing 35,244 deliveries"
paused=1
compose pause worker
publish
[[ "$(count_receipts)" == "$previous" ]]
compose unpause worker
paused=0
wait_for_pass "$((passes + 1))"

echo "Restarting the worker and replaying the same input at new offsets"
compose restart worker
publish
wait_for_pass "$((passes + 2))"
echo "Both passes reconciled. PostgreSQL and Kafka are still running."
