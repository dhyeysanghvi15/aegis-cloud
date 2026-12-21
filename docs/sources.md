# Source notes and reproducibility

Aegis is a simulation. The repository contains no customer invoices, employer data, cloud credentials, production incident records or measured savings. The service names, teams, observations and intervention estimates are fictional. The [console image](console.png) is a Chromium capture of the exported Aegis app using its bundled data.

## Where the numbers come from

| Input or result | Source | How to inspect it |
| --- | --- | --- |
| Day, account, service, business units, revenue and cloud cost | [Synthetic generator](../aegis/charges.py) | Run `python -m aegis.cli generate --out build/deliveries.ndjson`. The last 14 days contain deliberate shifts in demand, rates and revenue. |
| Normalized billing import | [Two provider samples and one usage meter](../examples/focus) | Follow the [adapter walkthrough](focus.md) for the schema references, accepted categories, rounding and exclusions. This separate four-event example stays out of the demo history. |
| Access, deployment, health and billing observations | [Scenario catalog](../aegis/scenarios.py) and [timestamp assignment](../aegis/snapshot.py) | Inspect the three observations attached to each case. Source labels such as CloudTrail identify the kind of evidence being simulated. |
| Loss frequency, consequence, action cost, disruption and control effectiveness | [Scenario catalog](../aegis/scenarios.py) | Treat them as explicit scenario assumptions. The planner sliders vary their economic weight. |
| Forecast and backtest | [Forecast implementation](../aegis/forecast.py) and [tests](../tests/test_forecast.py) | Recreate the [time-ordered evaluation](forecast.md) using only the synthetic histories. |
| Bill, shared cost and margin | [ClickHouse models](../warehouse/sql) | Run [warehouse verification](../warehouse/README.md). Its controls use the same underlying synthetic source as the Python ledger. |
| Published portfolio, cases and plan | [Snapshot](../web/public/snapshot.json) and [decision report](decision-report.json) | Run `make validate` to regenerate both products and compare them byte for byte. |
| Latency and replay observations | [Worker drill](stream.md) | Timings cover three local trials on the fixed fixture. Results will vary across machines. |

The scoring thresholds, mitigation options and review assignments are design choices for this project. They carry no vendor certification, regulatory interpretation or recommendation to change a real resource.

## Implementation references

- The [billing import guide](focus.md) links the FinOps Foundation FOCUS 1.0 definitions and AWS and Azure column references for this subset.
- [Ridge regression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html) fits the baseline. The independent optimization check uses [SciPy mixed-integer programming](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html). The [planner](../aegis/planner.py), [paired simulation](../aegis/stress.py) and [evaluation procedure](forecast.md) live here.
- [franz-go](https://github.com/twmb/franz-go) publishes the fixture. [Confluent's Python client](https://github.com/confluentinc/confluent-kafka-python) consumes it. [Psycopg](https://www.psycopg.org/psycopg3/docs/) handles PostgreSQL transactions.
- [Open Policy Agent](https://www.openpolicyagent.org/docs/) evaluates the [Rego policy](../policy/workflow.rego). The [API store](../aegis/workflow_store.py) coordinates reviews with [database constraints](../aegis/workflow.sql).
- [Terraform configuration](../deploy/terraform), [Compose services](../compose.yaml), [Prometheus rules](../deploy/prometheus) and [Grafana provisioning](../deploy/grafana) specify the infrastructure used by the lab. The [verification workflow](../.github/workflows/ci.yml) documents the test environment.
- [Next.js](https://github.com/vercel/next.js), [React](https://github.com/facebook/react) and [Inter](https://github.com/rsms/inter) underpin the console. Its SVG charts and interactive controls are in [web/components](../web/components). The [browser suite](../web/tests/test_console.py) checks the static export under the real Pages base path.

## Licenses and dependencies

Aegis source and synthetic fixtures are available under the [MIT license](../LICENSE), copyright 2026 Dhyey Sanghvi. Retain that notice with copies or substantial portions. Third-party packages and container images retain their respective licenses.

| Component | Versions and notices |
| --- | --- |
| Browser bundle | [npm lockfile](../web/package-lock.json), [web notices including Inter's SIL Open Font License](../web/public/THIRD-PARTY-NOTICES.txt) and [Aegis notice](../web/public/LICENSE.txt) |
| Collector | [Go modules](../collector/go.mod), [module checksums](../collector/go.sum) and [binary notices](../collector/THIRD-PARTY-NOTICES.txt) |
| Python | [Runtime lock](../requirements.txt) and [development lock](../requirements-dev.txt). Their input files are [requirements.in](../requirements.in) and [requirements-dev.in](../requirements-dev.in). |
| Platform | [Compose image references](../compose.yaml), [API container](../Dockerfile), [collector container](../collector/Dockerfile), [ClickHouse runner](../warehouse/check.sh) and [provider lockfile](../deploy/terraform/.terraform.lock.hcl) |

The public site ships the exported console and static data. Local builds fetch backend libraries, images and providers separately. Review their individual license terms before redistributing a combined image.
