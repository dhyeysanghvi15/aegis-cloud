# Aegis · Cloud security and FinOps

[![Verification](https://github.com/dhyeysanghvi15/aegis-cloud/actions/workflows/ci.yml/badge.svg)](https://github.com/dhyeysanghvi15/aegis-cloud/actions/workflows/ci.yml)
[![Console and Pages](https://github.com/dhyeysanghvi15/aegis-cloud/actions/workflows/pages.yml/badge.svg)](https://github.com/dhyeysanghvi15/aegis-cloud/actions/workflows/pages.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-16796f)](LICENSE)

**[Open the live demo](https://dhyeysanghvi15.github.io/aegis-cloud/)**  ·  [Read the case study](https://dhyeysanghvi.com/projects/aegis-cloud)  ·  [Try the action planner](https://dhyeysanghvi15.github.io/aegis-cloud/#plan)  ·  [Run the stack](docs/operations.md)

**Go · Python · Kafka · PostgreSQL · AWS and Azure simulation**

I built Aegis to help an engineer decide which cloud cost changes warrant a security investigation. In the [local replay](#run-it-locally), two passes produce **70,488 receipts for 34,560 unique charges**. The warehouse audit checks that replaying the stream preserves the totals.

A checkout service ran **$23,137 over forecast**. A storage archive ran **$48 over**. Which one should the security team investigate first?

I built Aegis to answer that question across a fictional AWS and Azure portfolio. It connects hourly cloud charges to business activity, access changes and service health. Analysts can explain a cost increase, choose a response within two resource limits and take it through security and finance review.

[![Aegis dashboard with the spend forecast, priority cases and a proposed six-action plan](docs/console.png)](https://dhyeysanghvi15.github.io/aegis-cloud/)

> The public demo runs in the browser with synthetic data. You can change assumptions, simulate votes and export results without an account. Reloading clears the session. The local stack runs Kafka, PostgreSQL and Open Policy Agent for persistent review and replay tests. Neither mode changes cloud resources.

## A two-minute investigation

**1. Compare the evidence.** Open these three cases from the same 14-day window. A spend threshold alone would put them in the wrong order.

| Case | Spend vs. baseline | Evidence | Decision |
| --- | ---: | --- | --- |
| [Harbor Archive](https://dhyeysanghvi15.github.io/aegis-cloud/#case/AE-103) · AWS | +$47.89 | A new external reader has access to restricted data. The grant alone cannot establish a download. | **Contain** and review access |
| [Beacon Checkout](https://dhyeysanghvi15.github.io/aegis-cloud/#case/AE-102) · Azure | +$23,137.02 | An approved launch brought more paid orders. Cost per order fell 6.03%. | **Monitor** conversion |
| [Atlas Inference](https://dhyeysanghvi15.github.io/aegis-cloud/#case/AE-101) · AWS | +$72,719.49 | A role change preceded an unowned GPU deployment. Unit cost explains $71,462.93 of the increase. | **Contain** the unowned pool and preserve serving capacity |

**2. Challenge the plan.** In the [action planner](https://dhyeysanghvi15.github.io/aegis-cloud/#plan), keep both clouds selected. Raise the $60,000 budget to $70,000. The same six actions win. Reset, then increase engineering capacity from 20 to 21 days. The new combination adds **$11,128.37** in modeled value. Set avoided exposure to zero to see which controls would lose funding under a purely financial objective.

**3. Review a change.** Open [Harbor Archive](https://dhyeysanghvi15.github.io/aegis-cloud/#case/AE-103), choose **Compare actions** and propose **Restrict the archive**. Approve as security, switch to finance and inspect the audit events. Try advancing the clock by 24 hours before a final vote on another case.

**4. Brief a stakeholder.** Compare the worst 5% of simulated losses in [Data & models](https://dhyeysanghvi15.github.io/aegis-cloud/#quality). Export a plan or print the [executive report](https://dhyeysanghvi15.github.io/aegis-cloud/#report). The tail analysis holds the default plan fixed so each row isolates the effect of shared shocks.

## What the recommendation is worth

The default plan uses **20 engineer-days and $46,500**. It leaves $13,500 of funding unused. The largest contributor to its value is reduced exposure, which must be reported separately from projected bill savings.

| 30-day estimate | USD |
| --- | ---: |
| Lower cloud charges | +$248,908.91 |
| Implementation expense | −$46,500.00 |
| Contribution lost during changes | −$13,500.00 |
| **Direct benefit** | **$188,908.91** |
| Estimated business loss avoided | +$320,076.80 |
| **Modeled net value** | **$508,985.71** |

These estimates depend on explicit [scenario assumptions](aegis/scenarios.py). The [decision analysis](docs/decisions.md) shows each action, the sensitivity runs, the effect of correlated losses and the model's limits. The [machine-readable report](docs/decision-report.json) records the inputs and outputs in cents.

## How it works

```mermaid
flowchart TD
  A["Synthetic hourly deliveries"] --> B["Go collector and Kafka"]
  C["Normalized AWS and Azure samples"] --> B
  B --> D["Python worker and PostgreSQL ledger"]
  A --> E["ClickHouse reconciliation"]
  D --> F["Validated fixture and forecast"]
  G["Access and service evidence"] --> H["Case rules and exact planner"]
  F --> H
  H --> I["Versioned decision snapshot"]
  I --> J["Next.js browser simulation"]
  I --> K["FastAPI review service"]
  I --> E
  K --> L["OPA authorization"]
  K --> M["PostgreSQL votes and audit"]
```

The full fixture and the four-row billing example are separate replay exercises. The published snapshot uses the full fixture. Verification rebuilds it from the PostgreSQL ledger and requires a byte-for-byte match. ClickHouse independently calculates charges and margin from the same raw fixture and checks the result against the snapshot.

| Engineering question | Implementation and evidence |
| --- | --- |
| Can a restart bill the same hour twice? | The [streaming worker](docs/stream.md) records receipts by Kafka coordinate and charges by event ID. A forced exit after the first database commit left 1,000 receipts with no offsets committed. Recovery reached zero lag across three partitions. |
| Do the invoices reconcile? | The [ClickHouse models](warehouse/README.md) allocate shared spend by usage, distribute fractional cents and bridge changes in margin. All **$2,766,592.35** of synthetic charges reconcile across 1,440 workload-days. Fault tests include offsetting errors that preserve the grand total. |
| How much did demand explain? | [Ridge regression](docs/forecast.md) models weekday patterns and trend. Across 720 synthetic pre-incident workload-days, weighted absolute percentage error was **0.6625%** against **1.1650%** for repeating the prior week. |
| Which fixes fit? | The [optimizer](aegis/planner.py) considers 27 alternatives across 12 cases with six hard exclusions. Tests compare the exact solution with a [separate mixed-integer solver](tests/test_decisions.py) across 32 budget and capacity combinations. |
| What if failures happen together? | The [stress model](aegis/stress.py) pairs 10,000 trials before and after treatment at each of three shared-shock weights. With 30% shared trials, average loss in the worst 5% falls from $1.78M to $695K in the simulation. |
| What if two reviewers race? | [OPA and PostgreSQL](docs/workflow.md) enforce roles, revisions, deadlines and a single applied action. The final vote, audit events and simulated effect commit together. A policy outage prevents new approvals. |
| How do operators know it works? | [Prometheus and Grafana](docs/operations.md) track target availability, offset commit age, receipt rates and HTTP latency. Integration tests query all 11 dashboard panels through Grafana. [Terraform](deploy/terraform) tests the API and OPA sidecar against a mock Kubernetes provider. |

The [case catalog](https://dhyeysanghvi15.github.io/aegis-cloud/#cases) also covers residency restrictions, preservation holds, missing change evidence, retry amplification, expiring commitments, partner discounts, inference fallback, emergency access and a failover with unsettled orders.

## Run it locally

```bash
git clone https://github.com/dhyeysanghvi15/aegis-cloud.git
cd aegis-cloud
```

### Console only

Use Node.js 24 and npm. No API or cloud credentials are needed.

```bash
cd web
npm ci
npm run dev
```

Open [localhost:3000/aegis-cloud/](http://localhost:3000/aegis-cloud/). If Grafana is running on port 3000, use `npm run dev -- --port 3001` and open [port 3001](http://localhost:3001/aegis-cloud/) instead.

### Full integration drill

From the repository root, use Docker with Linux containers, Compose v2, Bash, make, curl, jq and Python 3.12. Free ports 3000, 8080, 9090 and 9091. The checks create and clean up disposable resources on the local Docker engine.

```bash
make verify
make warehouse
```

The first command pauses ingestion, catches up, restarts, replays, compares the rebuilt snapshot, exercises approvals and stops OPA to check failure handling. After two passes expect **70,488 receipts and 34,560 unique charges**. The second command runs the independent SQL audit and writes `build/warehouse.json`.

To keep the lab running for inspection, follow the [operations guide](docs/operations.md). The [API walkthrough](docs/workflow.md) includes request bodies and expected status codes. Local development credentials are public. Use only synthetic data in a private environment.

### Rebuild the analysis

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
make validate
python -m pytest -q tests/test_decisions.py tests/test_forecast.py tests/test_focus.py
```

`make validate` regenerates the snapshot and decision reports under `build/` and compares them with the committed versions. To inspect the separate CSV-to-event path, follow the [FOCUS 1.0 subset walkthrough](docs/focus.md). Raw provider exports need normalization first.

### Verify changes

- **Backend** · Run `make check` with the Python environment above, Go 1.25.7, a C compiler for race detection and OPA 1.12.3. Set `DATABASE_URL` and `OPA_URL` as [documented](docs/workflow.md) to include database and policy integration tests. Those tests skip when their services are absent.
- **Browser** · In the Python environment, run `python -m pip install playwright==1.56.0`, `python -m playwright install --with-deps chromium` and `make web`. The suite tests the production export under its Pages prefix, including all 12 cases, print output, planner parity, vote conflicts and four viewport widths.
- **Infrastructure** · Run the [offline plan checks](docs/operations.md#test-without-a-cluster). They use a mock Kubernetes provider after initialization. No cluster or cloud account is provisioned by CI.

See the [backend workflow](.github/workflows/ci.yml) and [browser and publication workflow](.github/workflows/pages.yml) for the full commands. The hosted app contains only the static export. API proposals in the local lab do not spend a shared budget or trigger cloud automation.

## Source and license

[Source notes, assumptions and third-party notices](docs/sources.md) · [MIT license](LICENSE) · [Dhyey Sanghvi](https://dhyeysanghvi.com/)
