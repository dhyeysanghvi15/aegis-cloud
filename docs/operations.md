# Run and diagnose Aegis

Aegis serves a fixed decision snapshot. The ledger can be empty when the API starts. The integration check loads a fresh database through Kafka, regenerates the snapshot and requires every byte to match the file that the API served. The review workflow records simulated effects in a separate set of tables.

## One-command verification

Use Docker with Linux containers, recent Compose v2 with `--wait`, Bash, curl, jq and standard Unix tools. Allow roughly 6 GB of Docker memory. Choose a local Unix-socket Docker context, unset `DOCKER_HOST` and leave ports 8080, 9091, 9090 and 3000 free. Run this command from the repository root.

```bash
bash scripts/stack-smoke.sh
```

The [stack check](../scripts/stack-smoke.sh) creates a new Compose project, generates temporary role tokens and removes the project's containers, networks and volumes on exit. It runs the following checks.

| Stage | Evidence required |
| --- | --- |
| Start the API before loading the ledger | The served snapshot and default budget allocation equal the repository versions. In 1,000 paired trials, the selected remedies lower mean modeled loss without increasing average loss in the worst 5% of outcomes. |
| Pause and resume the [consumer](../scripts/stream-smoke.sh) | Publishing 35,244 messages while paused adds zero receipts. On resume all three partitions drain and all 34,560 charges reconcile. |
| Restart and replay | New offsets produce 70,488 total receipts. Full-row and receipt verification still finds exactly 34,560 distinct charges. |
| Rebuild from PostgreSQL | The generated JSON matches [snapshot.json](../web/public/snapshot.json) byte for byte. |
| Exercise [independent review](../scripts/workflow-smoke.py) | Unauthorized requests fail, the assigned reviewers approve, and resubmission results in one audited simulated effect. |
| Stop OPA | Readiness and an eligible new proposal return HTTP 503. No proposal row is inserted. Readiness recovers when OPA restarts. |
| Check monitoring | Prometheus evaluates five rule test scenarios. Both targets scrape successfully and all eleven Grafana panel queries return data through the configured proxy. |

## Leave a stack running

Run the following commands instead to keep the local databases and inspect the services. The first build downloads container images and locked Python and Go dependencies. The Go collector runs only while publishing.

```bash
docker compose up --build -d --wait
bash scripts/stream-smoke.sh
docker compose exec -T api python scripts/workflow-smoke.py
docker compose exec -T api python -m aegis.cli build --database --output /tmp/rebuilt.json
docker compose exec -T api cat /tmp/rebuilt.json | cmp - web/public/snapshot.json
```

The [Compose file](../compose.yaml) binds the published ports to loopback. PostgreSQL, Kafka and OPA have no published ports. The lab uses plaintext service connections, a public development database password and a read-only anonymous Grafana viewer. Only use synthetic data on a private machine. To change the public role tokens, export distinct values of at least 24 printable ASCII characters without spaces for `AEGIS_ANALYST_TOKEN`, `AEGIS_SECURITY_TOKEN` and `AEGIS_FINANCE_TOKEN` before startup. See the [review walkthrough](workflow.md) for API requests.

| Local endpoint | Interpretation |
| --- | --- |
| [API docs](http://127.0.0.1:8080/docs) and [readiness](http://127.0.0.1:8080/healthz) | The API checks PostgreSQL access and evaluates an OPA decision. |
| [Worker readiness](http://127.0.0.1:9091/healthz) | The worker has assigned partitions and a recent heartbeat. Query partition lag to verify progress. |
| [Grafana](http://127.0.0.1:3000/d/aegis-cloud) | Case counts and 30-day modeled exposure describe the loaded snapshot. Ledger receipts and HTTP latency come from running processes. |
| [Prometheus](http://127.0.0.1:9090/alerts) | Alerts evaluate locally every five seconds. Notification delivery is outside this lab. |

A process restart resets its counters. Kafka receipts in PostgreSQL survive a worker restart. The snapshot's quality counts describe **one** source pass even after replay. A growing commit age is normal when there are no new messages.

### Investigate a mismatch

Inspect the containers, offsets and durable dispositions before resetting anything.

```bash
docker compose ps --all
docker compose logs --tail 50 worker api opa
docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka:9092 --group aegis-ledger --describe
docker compose exec -T postgres psql -U aegis -d aegis -c \
  "SELECT outcome, count(*) FROM ledger_receipts GROUP BY outcome ORDER BY outcome"
```

On a fresh project after two passes, expect 34,560 accepted, 35,640 duplicate and 288 invalid receipts. A conflict means an immutable event ID arrived with changed content. Quarantined records are available in the database for inspection. A zero partition lag confirms consumption through the observed offsets. The full verifier also checks the charge fields and expected receipt set.

| [Alert](../deploy/prometheus/alerts.yml) | First response |
| --- | --- |
| `AegisScrapeFailed` | After 20 seconds of failed scrapes, examine health and service logs. A worker paused during a drill can trigger this alert. Use `docker compose unpause worker` if necessary. |
| `AegisLedgerConflict` | Stop publishing the snapshot. Compare the conflicting delivery with the stored charge and identify the producer that reused the ID. |
| `AegisInvalidChargeRate` | More than 2% of deliveries were invalid for 30 seconds. Inspect recent changes to amount signs, units and the event schema. |
| `AegisAPIErrors` | Five or more estimated server errors in two minutes persisted for 15 seconds. Check OPA, then PostgreSQL. Reuse the original request ID after an uncertain response. |

If the worker exits after retry exhaustion, restore database or Kafka health, run `docker compose restart worker` and check whether all three lags drain. Kafka uses a single local broker with a 24-hour retention setting. Losing the log volume, or exceeding retention before consuming a record, can require rebuilding the lab from the fixture.

Use `docker compose down` to stop while preserving PostgreSQL and Kafka state. Use `docker compose down -v` only when deliberately discarding this project's volumes, including its decision history. Reset both stores together to keep Kafka coordinates and database receipts aligned.

## Optional Kubernetes deployment

[Terraform](../deploy/terraform) deploys the **decision API and an OPA sidecar** to an existing Kubernetes namespace. It leaves Kafka, database provisioning, ingestion and observability to the operator. Scaling the API increases decision-serving capacity. It does not increase partition throughput.

### Test without a cluster

Terraform 1.7 or later downloads the pinned Kubernetes provider at initialization. The five plan tests mock the provider, check workload isolation and scaling, and reject a mutable image, a single replica and a system namespace.

```bash
terraform -chdir=deploy/terraform init -backend=false -lockfile=readonly
terraform -chdir=deploy/terraform fmt -check -recursive
terraform -chdir=deploy/terraform validate
terraform -chdir=deploy/terraform test
```

### Requirements for a real rollout

- Use a dedicated namespace named `aegis` or set `TF_VAR_namespace`. Provide metrics-server, a network plugin enforcing NetworkPolicy and a cluster with enough capacity for a surge pod.
- Supply a pre-existing Secret named `aegis-runtime` with exactly `DATABASE_URL` and the three role-token keys above. The API needs schema initialization and read/write access to the workflow tables. OPA receives no database or reviewer credentials.
- The network policy permits TCP 8080 from same-namespace pods labeled `aegis-client=true`, PostgreSQL TCP 5432 to same-namespace pods labeled `aegis-postgres=true`, and DNS to `k8s-app=kube-dns` pods in `kube-system`. Adjust the DNS selectors if the cluster uses different labels or a node-local resolver. Review other additive policies.
- Build the [API image](../Dockerfile) including its snapshot, make it available to the cluster and set `TF_VAR_api_image` to its full registry reference ending in `@sha256:` and 64 lowercase hex digits. Set `KUBE_CONFIG_PATH` and `KUBE_CTX` to the intended kubeconfig file and context. Keep state private and separate for each cluster.

```bash
terraform -chdir=deploy/terraform plan
```

Review the target namespace, image digest, policy hash and replica limits before applying a plan. The service is ClusterIP only. With the defaults, the HPA targets 65% of requested CPU across the two containers and scales from two to six pods. It waits for a five-minute stabilization window and removes at most one pod per minute. Terraform ignores the replica count after creation so later applies preserve HPA decisions.

Each pod runs without a service account token, as a non-root user with read-only container filesystems and all capabilities dropped. OPA listens on pod loopback and mounts a content-addressed policy. Policy changes trigger a rollout. Readiness drains traffic when a dependency fails. A TCP liveness probe avoids restarting the API solely because PostgreSQL or OPA is unavailable. The disruption budget permits one voluntary eviction at a time. The rolling update permits one surge and zero unavailable replicas.

After a rollout, inspect health and scaling with the intended context.

```bash
kubectl --kubeconfig "$KUBE_CONFIG_PATH" --context "$KUBE_CTX" -n "${TF_VAR_namespace:-aegis}" \
  get deployments,pods,services,hpa,pdb,networkpolicies
```

If the HPA reports unknown CPU, check metrics-server and CPU requests. If a rollout stalls, check pod events, the image digest, Secret keys, database routing and policy access. To roll back a version, restore its image digest and policy file together and review a fresh Terraform plan. Restart pods after rotating credentials supplied through environment variables.
