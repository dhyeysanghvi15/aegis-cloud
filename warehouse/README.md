# Can we account for every cent of cloud spend?

Aegis processed **$2,766,592.35 in synthetic charges** between August 23 and December 20, 2026. The ClickHouse models independently reconstruct hourly spend from raw deliveries and compare each workload and day with the [dashboard snapshot](../web/public/snapshot.json). They also calculate a shared-cost allocation and explain two weeks of margin changes.

## Reproduce the report

Run from the repository root with Python 3.12, Docker and curl.

```bash
bash warehouse/check.sh --out build/warehouse.json
```

The script generates the input, starts a disposable ClickHouse 25.3.6.56 container on a local port with random credentials, runs the models and tests, and removes the container. It uses the Python standard library. The resulting JSON has a summary plus all ten invoices, sixty allocations and twelve account margin bridges. All monetary values are signed USD cents. A failing check exits with a nonzero status before writing the report.

To use a running ClickHouse instance on loopback, set `CH_PORT`, `CH_USER` and `CH_PASSWORD` in your shell and run `bash warehouse/check.sh --existing --out build/warehouse.json`. The account needs permission to create and drop a scratch database. The runner generates a fresh name on each invocation and drops only that database when it finishes. The default HTTP port is 8123.

## Results from the frozen snapshot

The [landing table](sql/01_landing.sql) received 35,244 records. ClickHouse rejected 144 invalid charges before [deduplication](sql/03_charges.sql), so their valid counterparts survived. Removing 540 exact retries left **34,560 distinct events**. Every one of the 1,440 [workload-days](sql/04_daily.sql) contained 24 different hours. All daily costs, revenues, usage counts and workload dimensions matched the Python control ledger.

| Cloud | Billed | Shared pool | Assigned to accounts | Unreconciled |
|---|---:|---:|---:|---:|
| AWS | $1,388,773.67 | $69,438.54 | $1,388,773.67 | $0.00 |
| Azure | $1,377,818.68 | $68,890.80 | $1,377,818.68 | $0.00 |
| Total | $2,766,592.35 | $138,329.34 | $2,766,592.35 | $0.00 |

Each billing account represents a tenant. The [allocation model](sql/05_allocations.sql) sets aside 5% of each account’s monthly bill, rounded down to cents, and redistributes that pool by usage within the same cloud and month. It assigns leftover cents by largest fractional remainder, breaking ties by account ID. Each tenant’s final cost equals its bill minus its contribution plus its allocation.

The [invoice model](sql/06_invoices.sql) derives its controls from the frozen Python ledger. August and December reflect only the dates covered. Both paths use the same synthetic generator, so agreement verifies processing and arithmetic. Checking actual provider bills would require independent invoice exports and a policy for taxes, credits and currency conversion.

## Why did margin change?

The [bridge](sql/07_margin_bridge.sql) compares November 23–December 6 with December 7–20. Margin is revenue less direct cloud spend, before the optional allocation. ClickHouse computes both periods from raw charges. The [control ledger](sql/02_controls.sql) supplies the forecast baseline and volume and rate effects once per workload. The bridge tests whether those effects explain realized margin at each account.

| Margin contribution | AWS | Azure |
|---|---:|---:|
| Opening margin | $320,326.58 | $373,961.65 |
| Revenue change | +$6,309.88 | +$135,093.71 |
| Prior spend minus expected spend | −$916.24 | −$1,241.51 |
| Volume effect | −$12,292.62 | −$26,287.58 |
| Rate effect | −$108,660.61 | −$92,369.06 |
| Closing margin | $204,766.99 | $389,157.21 |
| Unexplained balance | $0.00 | $0.00 |

AWS lost $115,559.59 of margin. Rate changes explain $108,660.61 of that loss. Azure’s revenue growth covered higher costs, lifting margin by $15,195.56.

## How the tests catch false agreement

The [fault checks](checks.py) run after the clean [audit](sql/audit.sql) in the disposable database. They modify only the scratch tables.

| Injected change | Expected evidence |
|---|---|
| Move one cent between two days in the same month | Two daily mismatches despite a balanced invoice |
| Add one cent to a single daily control | One daily mismatch and one invoice failure |
| Change a single rate effect by one cent | One account bridge fails while the daily ledger still balances |
| Change the cost of an existing event ID | One conflicting payload |
| Replace one hour with a retry | Same delivery count, one incomplete workload-day |
| Split two cents across three equal weights in both input orders | Accounts A and B each get one cent both times |
