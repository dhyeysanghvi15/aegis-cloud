# Replaying a cloud bill safely

An hourly charge can arrive twice if a collector retries. The consumer can also die after persisting a charge and before committing its Kafka offset. Aegis records **one financial fact per event ID** and **one receipt per Kafka coordinate** so those failures have different, testable outcomes.

## Run the two-pass drill

Use a local Docker engine, recent Compose v2, Bash and a free loopback port 9091. From the repository root run

```bash
bash scripts/stream-smoke.sh
```

The [script](../scripts/stream-smoke.sh) builds the collector and worker, creates the topic and pauses consumption. It publishes one pass, checks that PostgreSQL hasn't advanced, resumes the worker, verifies all three partitions have numeric zero lag and reconciles the data. Then it restarts the worker and sends the exact file again.

| Cumulative result on a fresh project | After catch-up | After restart and replay |
| --- | ---: | ---: |
| Kafka deliveries with receipts | 35,244 | 70,488 |
| Accepted charges | 34,560 | 34,560 |
| Duplicate deliveries | 540 | 35,640 |
| Invalid deliveries | 144 | 288 |
| Conflicts | 0 | 0 |

The lab stays up for inspection. On a subsequent run, the script verifies completed passes before adding two more. If an earlier run is incomplete, inspect it first or use a separate Compose project. `docker compose down` stops the services and keeps the data. See the [operations guide](operations.md) for recovery, port assignments and the full API and monitoring drill.

## What happens to each delivery

1. The [Go collector](../collector/main.go) reads NDJSON from standard input. It keys records by `event_id`, falling back to a stable digest for unkeyable input. Original line bytes survive transport apart from the line ending. Each send waits for acknowledgement by all in-sync replicas. The client enables idempotent production and limits each submission to 1,000 records or 4 MiB of values. A line over 512 KiB or an unconfirmed batch fails the command.
2. The [worker](../aegis/worker.py) receives up to 1,000 messages. It checks prior receipts by topic, partition and offset. A repeated coordinate with the same key and payload hash is already accounted for. Changed content at a previously used coordinate halts consumption.
3. New records must match all eleven fields of the [fixture](../aegis/charges.py). Validation checks the registered workload dimensions, ISO day, zero-padded event ID, Kafka key, hour, nonnegative integer cents and positive units. Duplicate JSON fields, malformed UTF-8, booleans as integers and values outside signed 64-bit range fail validation.
4. Inside one PostgreSQL transaction, the worker bulk-loads valid candidates into a temporary table. A unique key and `ON CONFLICT DO NOTHING` preserve the first committed value. The worker compares every later delivery to that value and writes its disposition alongside the original Kafka coordinate.
5. Only after PostgreSQL commits does the consumer synchronously commit each partition's next offset. Transient database failures trigger up to four retries with delays of 0.25, 0.5, 1 and 2 seconds. A failed or partial offset commit stops the process. Once the cause is resolved, restart the worker to resume from the group's durable offsets.

| Disposition | Rule | Where to inspect |
| --- | --- | --- |
| `accepted` | First valid value for this ID | `charges` and `ledger_receipts` |
| `duplicate` | New coordinate, same validated fields | `ledger_duplicates` |
| `conflict` | New coordinate, same valid ID, different valid value | `ledger_quarantine` with original bytes |
| `invalid` | Malformed message, wrong key or failed domain check | `ledger_quarantine` with reason and original bytes, or NULL for a Kafka tombstone |

Every 64th valid source charge has a second copy. Every 240th has an additional negative-cost variant. Both variants use the original ID. Validating before deduplication keeps that negative amount visible in quarantine. Receipt retention grows with the number of deliveries, including replays.

## Inspect the ledger

```bash
docker compose exec -T postgres psql -U aegis -d aegis <<'SQL'
SELECT outcome, count(*) FROM ledger_receipts GROUP BY outcome ORDER BY outcome;

SELECT partition_id, kafka_offset, reason, octet_length(evidence) AS bytes
FROM ledger_quarantine ORDER BY partition_id, kafka_offset LIMIT 5;

SELECT workload, count(*) AS hours, sum(cost_cents) AS cost_cents
FROM charges GROUP BY workload ORDER BY workload;
SQL
```

Each workload should cover 2,880 hours. The verifier requires 12 workloads × 120 UTC days × 24 hours. Within that bounded domain, it compares every field of every charge against the reference. It also checks the multiplicities of payload digests, event IDs and dispositions, verifies the key on valid records and rehashes quarantined bytes. It reads both tables in one repeatable-read snapshot. The [database reconstruction](../aegis/snapshot.py) separately checks all charges against the deterministic generator before building the decision snapshot.

## Native commands

Use Python 3.12 with the [development dependencies](../requirements-dev.txt), Go 1.25, a disposable PostgreSQL database in `DATABASE_URL` and a local plaintext Kafka broker. The topic needs three partitions. The defaults are `KAFKA_BROKERS=127.0.0.1:9092`, `KAFKA_TOPIC=aegis-charges` and `KAFKA_GROUP=aegis-ledger`. The collector also accepts `-brokers` and `-topic`. The [binary notices](../collector/THIRD-PARTY-NOTICES.txt) are included in its container.

```bash
# Terminal 1, after creating the topic
python -m aegis.worker consume
```

```bash
# Terminal 2, same environment
mkdir -p build
(cd collector && go build -o ../build/collector .)
python -m aegis.cli generate --out build/charges.ndjson
build/collector < build/charges.ndjson
# Once lag reaches zero on every partition
python -m aegis.worker verify --passes 1 < build/charges.ndjson
python -m aegis.cli build --database --output build/from-db.json
cmp build/from-db.json web/public/snapshot.json
```

For a second publish, keep the same input and change `--passes` to `2`. The API snapshot always describes a single pass. Process counters at `/metrics` reset on restart. The `/healthz` endpoint checks assignment and a recent worker heartbeat. A healthy worker can still be behind.

## Failure tests

```bash
(cd collector && go test -race -cover ./...)
python -m pytest -q tests/test_worker.py
```

With `DATABASE_URL` set, the [PostgreSQL tests](../tests/test_worker.py) create isolated schemas. They force a receipt write failure, simulate offset commit failure, interrupt a database connection and race two consumers submitting different values for one ID. The full two-pass test then changes a valid row, a receipt hash and a quarantined payload without changing any table counts. Verification must reject all three changes.

### Crash after the database commit

On an empty lab with a new topic and consumer group, publish the generated file before starting a consumer. Run this single-use test process in place of the normal worker. It exits with code 83 immediately after the first successful batch write. This test hook exists only in the process below.

```bash
python - <<'PY'
import os
from aegis import worker

write = worker.Ledger.write

def stop_after_write(self, batch):
    result = write(self, batch)
    if batch:
        print(result, flush=True)
        os._exit(83)
    return result

worker.Ledger.write = stop_after_write
worker.consume()
PY
```

Inspect `ledger_receipts` and the group offsets, then start the regular worker with that same group. Use `verify --passes 1` after it catches up. In a native run, 1,000 receipts survived the forced exit while all three offsets were still unset. After recovery, the worker reached zero lag with exactly 35,244 receipts and 34,560 unique charges. The rebuilt snapshot matched the published file byte for byte.

## Measured native runs

Three trials used one Kafka 4.1.2 broker with three partitions, a fresh PostgreSQL 17.8 database per trial, one Python 3.12.16 worker and a Go 1.25.7 collector. All processes ran locally on Linux x86-64. Each trial used a new topic and group.

| Observed interval | Trial 1 | Trial 2 | Trial 3 | Median |
| --- | ---: | ---: | ---: | ---: |
| Resume paused worker → 35,244 receipts | 3.343 s | 2.793 s | 2.552 s | 2.793 s |
| Start second publish → 70,488 receipts | 2.977 s | 3.068 s | 2.512 s | 2.977 s |

For the first interval, the process was stopped with `SIGSTOP` and the entire file was acknowledged by Kafka before timing began. A query confirmed an empty receipt table. The timer started just before `SIGCONT`. The second interval began after a clean restart and readiness check, just before invoking the collector again. A separate process queried the receipt count with a 250 ms delay between attempts. The intervals include polling overhead. Lag inspection and full reconciliation ran after each timer stopped. All six checks reached zero lag on every partition and passed with zero discrepancies. These short local observations describe this fixture and machine only.

## Scope

These are at-least-once deliveries with idempotent database effects. The single broker has a replication factor of one. Recovery needs retained Kafka records and the corresponding PostgreSQL ledger. A lost broker volume, unrecoverable disk failure or expired unconsumed log segments can require regeneration from the source. Use only synthetic records here. Quarantine retains raw bytes, and the local setup has plaintext transport and a fixed workload registry.
