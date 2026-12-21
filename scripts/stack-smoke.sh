#!/usr/bin/env bash
# One disposable local project. Never reset a developer's existing ledger.
set -euo pipefail
cd "$(dirname "$0")/.."
for tool in docker jq curl cmp; do command -v "$tool" >/dev/null; done
context=$(docker context show)
endpoint=$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}')
if [[ $endpoint != unix://* || -n ${DOCKER_HOST:-} ]]; then
    echo 'Select a local Unix-socket Docker context and unset DOCKER_HOST.' >&2
    exit 1
fi

token() { od -An -N 24 -tx1 /dev/urandom | tr -d '[:space:]'; }
AEGIS_ANALYST_TOKEN=$(token)
AEGIS_SECURITY_TOKEN=$(token)
AEGIS_FINANCE_TOKEN=$(token)
export AEGIS_ANALYST_TOKEN AEGIS_SECURITY_TOKEN AEGIS_FINANCE_TOKEN
run=$(token)
export COMPOSE_PROJECT_NAME="aegis-check-${run:0:18}"
export COMPOSE_FILE="$PWD/compose.yaml" DOCKER_CONTEXT="$context"
dc() { docker compose "$@"; }
cleanup() {
    local rc=$?
    if (( rc )); then
        dc ps --all || true
        dc logs --tail 40 || true
    fi
    dc down -v
}
trap cleanup EXIT
trap 'exit 130' INT TERM
api=http://127.0.0.1:8080
dashboard=http://127.0.0.1:3000/api
snapshot=web/public/snapshot.json
http() { curl --noproxy '*' --max-time 12 -s "$@"; }
query() {
    dc exec -T postgres psql -X -At -U aegis -d aegis -v ON_ERROR_STOP=1 -c "$1"
}
wait_for() {
    local deadline=$((SECONDS + 100))
    until "$@"; do
        if (( SECONDS >= deadline )); then
            echo "Timed out waiting for $1" >&2
            return 1
        fi
        sleep 3
    done
}
ready() { http -f "$api/healthz" >/dev/null; }
panels() {
    local expr
    http -f "$dashboard/dashboards/uid/aegis-cloud" |
        jq -e '.dashboard.panels | length == 11' >/dev/null || return 1
    # Use the provisioned Grafana data source. Querying Prometheus directly
    # would miss a broken dashboard proxy, data source UID or network path.
    while IFS= read -r expr; do
        http -fG "$dashboard/datasources/proxy/uid/aegis-prom/api/v1/query" \
            --data-urlencode "query=$expr" |
            jq -e '.status=="success" and (.data.result | length>0)' >/dev/null || return 1
    done < <(jq -r '.panels[].targets[].expr' deploy/grafana/dashboards/aegis.json)
    http -fG http://127.0.0.1:9090/api/v1/query \
        --data-urlencode 'query=up{job=~"aegis-api|aegis-worker"}' |
        jq -e '.data.result | length==2 and all(.[]; .value[1]=="1")' >/dev/null
}

echo 'Starting the decision API and monitoring before loading the ledger'
dc up --build -d --wait --wait-timeout 180 api prometheus grafana
http -f "$api/v1/snapshot" | jq -e --slurpfile expected "$snapshot" '.==$expected[0]' >/dev/null
http -f -H 'Content-Type: application/json' --data '{}' "$api/v1/plan" |
    jq -e --slurpfile expected "$snapshot" '.==$expected[0].plan' >/dev/null
stress=$(jq -c '{selected:.plan.selected,trials:1000,seed:41}' "$snapshot")
http -f -H 'Content-Type: application/json' --data "$stress" "$api/v1/stress" |
    jq -e --argjson params "$stress" '
      (.selected|sort)==($params.selected|sort) and .trials==$params.trials and
      .baseline.mean > .residual.mean and
      .baseline.worst_5pct_mean >= .residual.worst_5pct_mean' >/dev/null
echo 'PASS snapshot, default portfolio and 1,000 paired stress trials'
dc exec -T prometheus /bin/promtool test rules /etc/prometheus/alerts.test.yml

bash scripts/stream-smoke.sh
dc exec -T api python -m aegis.cli build --database --output /tmp/rebuilt.json
dc exec -T api cat /tmp/rebuilt.json | cmp - "$snapshot"
echo 'PASS database reconstruction matches the published snapshot byte for byte'

dc exec -T api python scripts/workflow-smoke.py
applied=$(query "SELECT case_id FROM wf_proposals WHERE status='applied'")
action=$(jq -er --arg applied "$applied" \
    'first(.cases[] | select(.id != $applied) | .actions[] | select(.blocked==null and .net>0) | .id)' "$snapshot")
body=$(jq -nc --arg id "$action" '{request_id:"smoke-outage", action_id:$id}')

# A fresh, normally eligible action must never get a permissive fallback.
dc stop opa
[[ $(http -o /dev/null -w '%{http_code}' "$api/healthz") == 503 ]]
status=$(http -o /dev/null -w '%{http_code}' "$api/v1/proposals" \
    -H "Authorization: Bearer $AEGIS_ANALYST_TOKEN" -H 'Content-Type: application/json' --data "$body")
[[ $status == 503 ]]
[[ $(query "SELECT count(*) FROM wf_proposals WHERE request_id='smoke-outage'") == 0 ]]
[[ $(query "SELECT count(*) FROM wf_audit WHERE event='applied'") == 1 ]]
dc start opa
wait_for ready
echo 'PASS policy outage blocked the proposal and readiness recovered'
wait_for panels
echo 'PASS both metrics targets and all 11 dashboard queries'
