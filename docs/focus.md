# From a cloud charge to an hourly business cost

The optional [offline adapter](../aegis/focus.py) joins normalized AWS and Azure billing rows to a separate hourly business meter. It emits the same NDJSON contract the [Kafka worker](../aegis/worker.py) validates. All examples use synthetic data. Python 3.12's standard library handles the conversion locally, without cloud accounts or credentials.

## Run the example

From the repository root, use a fresh output directory. Keep it for the optional replay below.

```sh
out=$(mktemp -d)
python -m aegis.focus --usage examples/focus/usage.csv --out "$out/charges.ndjson" \
  examples/focus/aws.csv examples/focus/azure.csv
cat "$out/charges.ndjson"
```

Expected summary

```json
{"events": 4, "cost_cents": 2102, "revenue_cents": 12000, "units": 16}
```

| Source | Calculation | 12:00 UTC | 13:00 UTC |
| --- | --- | ---: | ---: |
| [AWS](../examples/focus/aws.csv) | $9.999999999999 in usage less $0.994999999999 in credit, split by 3 and 1 units | $6.76 | $2.25 |
| [Azure](../examples/focus/azure.csv) | $5.005 and $7.005 for two consecutive hours, with a fractional tie | $5.01 | $7.00 |

The adapter parses each decimal string with `Decimal`, then uses exact rational arithmetic for credits and unit shares. For each interval it divides net billed cost in proportion to the business units recorded in each hour. It rounds the total for each source and UTC day once, with half cents rounded up. It floors individual shares and distributes spare cents in descending fractional order, breaking ties by event ID. In the Azure example, rounding each hour independently would add an extra cent.

## Input boundaries

This is a narrow lab projection of FOCUS 1.0. The [AWS column dictionary](https://docs.aws.amazon.com/cur/latest/userguide/table-dictionary-focus-1-0-aws-columns.html) and [Microsoft Cost Management schema, version 1.0](https://learn.microsoft.com/en-us/azure/cost-management-billing/dataset-schema/cost-usage-details-focus) describe the source columns. FOCUS defines [BilledCost](https://focus.finops.org/docs/specification/v1-0/columns/cost-and-usage/billed-cost/) in billing currency and supports [additional charge categories and signs](https://focus.finops.org/docs/specification/v1-0/columns/cost-and-usage/charge-category/). This example has no provider certification. It requires normalized CSVs prepared before import. A raw provider export can include many more fields, rows and charge types.

Each file must use a UTF-8 header with exactly the columns below, in any order. Values must be printable without surrounding whitespace.

| Where | Columns | Lab convention |
| --- | --- | --- |
| Both | `ProviderName`, `SubAccountId`, `RegionId`, `ServiceName` | These four strings form the source key. Normalize providers to `AWS` or `Azure` and use synthetic account aliases. |
| Billing | `ChargePeriodStart`, `ChargePeriodEnd` | Inclusive start, exclusive end. Whole UTC hours in one day, including intervals ending at the next midnight. |
| Billing | `ChargeCategory`, `ChargeClass` | One pre-aggregated nonnegative `Usage` and optionally one negative `Credit` for the exact same key and interval. Leave the class blank. Corrections, purchases, taxes, adjustments, orphan credits and negative nets fail validation. |
| Billing | `BillingCurrency`, `BilledCost` | Only `USD` passes. No FX conversion. Plain signed decimal dollars, at most 16 digits before and 12 after the point. |
| [Business meter](../examples/focus/usage.csv) | `HourStart`, `Workload`, `Units`, `RevenueCents` | One row per covered source hour. Units must be positive and USD revenue nonnegative, both integers within signed 64-bit range. |

Use timestamps such as `2026-12-18T12:00:00Z`. The worker accepts dates from August 23 through December 20, 2026. Each source maps to one of the twelve [synthetic workload profiles](../aegis/charges.py), and each workload to one source. Provider and region must agree. Output account and service names come from the selected profile. Business revenue and units come exclusively from the meter, so a credit cannot duplicate either measure.

Submit every interval for a source-day together. Check that the normalized inputs preserve the intended subset's totals before importing. The adapter cannot detect a period omitted from both inputs or reconstruct discarded provider rows. The allocation estimates hourly costs from activity. Provider invoice totals can also include charges outside this subset.

### Replay and failure behavior

- Duplicate categories for the same interval, overlapping periods, ambiguous mappings and unmatched hours on either side fail the entire run. Input order has no effect on the output.
- The CLI stages and syncs a complete file beside the requested destination. A hard link publishes it only if the path is new. Use a local filesystem with hard-link support. Existing outputs are never overwritten.
- A new output path can reproduce the same immutable `workload:day:hour` IDs. The worker records duplicate deliveries separately and quarantines changed content under an existing ID.

## Optional Kafka replay

The four event IDs overlap the fixed demo. **Use a fresh topic, consumer group and disposable PostgreSQL database.** The standard snapshot builder and full-corpus verifier expect all 34,560 reference charges and intentionally reject this partial example.

The commands below use an isolated local lab with a Kafka 4.1.2 broker on loopback, a PostgreSQL 17 server on loopback, the repository's Python requirements, Go and Kafka's `kafka-topics.sh` on `PATH`. The PostgreSQL lab role needs permission to create a database. Keep the worker on a private host with port 9091 free. Run in the same Bash shell as the example above.

```bash
(
  set -eu
  run=$(python -c 'import uuid
print(uuid.uuid4().hex[:12])')
  db="focus_$run"
  export KAFKA_BROKERS=127.0.0.1:9092 KAFKA_TOPIC="aegis-focus-$run"
  export KAFKA_GROUP="aegis-focus-worker-$run"
  export DATABASE_URL="host=127.0.0.1 dbname=$db"
  python - "$db" <<'PY'
import psycopg, sys
from psycopg import sql
with psycopg.connect("host=127.0.0.1 dbname=postgres", autocommit=True) as db:
    db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(sys.argv[1])))
PY
  kafka-topics.sh --bootstrap-server "$KAFKA_BROKERS" --create \
    --topic "$KAFKA_TOPIC" --partitions 3 --replication-factor 1
  (cd collector && go build -o "$out/collector" .)
  python -m aegis.worker consume &
  worker=$!
  trap 'kill "$worker" 2>/dev/null || true; wait "$worker" || true' EXIT
  curl -fsS --retry 20 --retry-connrefused --retry-delay 1 http://127.0.0.1:9091/healthz
  "$out/collector" < "$out/charges.ndjson"
  "$out/collector" < "$out/charges.ndjson"
  python - "$out/charges.ndjson" <<'PY'
import json, os, psycopg, sys, time
from aegis.worker import rows
with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    for _ in range(30):
        counts = dict(db.execute("SELECT outcome, count(*) FROM ledger_receipts GROUP BY outcome"))
        if sum(counts.values()) >= 8:
            break
        time.sleep(1)
    print(counts)
    assert counts == {"accepted": 4, "duplicate": 4}
    with open(sys.argv[1]) as stream:
        assert rows(db) == list(map(json.loads, stream))
    print("All four rows match the input exactly")
PY
)
```

In a native replay on a fresh broker and PostgreSQL cluster, the Go collector published four records twice. The worker stored four accepted and four duplicate receipts. All four persisted charge rows matched their NDJSON payloads, with 2,102 cost cents, 12,000 revenue cents and 16 units. Dispose of the isolated lab after inspection. For local conversion and failure tests, install `requirements-dev.txt` and run `python -m pytest -q tests/test_focus.py`.
