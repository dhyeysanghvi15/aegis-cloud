# Review a cloud remedy

Aegis models a decision that needs both technical and financial review. An
analyst proposes restricting access to an archive. Security checks the
exposure, and finance assesses the cost and disruption. The final vote
records the estimated impact in PostgreSQL. No cloud account changes.

The hosted interface simulates this flow locally. The API described here
runs separately and persists decisions across restarts.

## Run the lab

From the repository root, start the API, PostgreSQL and Open Policy Agent
(OPA). The bundled Compose credentials are public and intended for a
local synthetic lab only.

```sh
docker compose up --build --wait api
docker compose exec -T api python scripts/workflow-smoke.py
```

The smoke test resolves `AE-101-A` in the bundled snapshot. Running it
again checks that a retry produces only one effect. The next example uses
a separate case. Interactive API documentation is available at
[localhost:8080/docs](http://127.0.0.1:8080/docs).

## Walk through the archive case

These examples use Bash, curl and the default demo credentials. If you
provided your own credentials, export the corresponding variables first.

```bash
api=http://127.0.0.1:8080/v1
analyst=${AEGIS_ANALYST_TOKEN:-local-demo-only-analyst-token}
security=${AEGIS_SECURITY_TOKEN:-local-demo-only-security-token}
finance=${AEGIS_FINANCE_TOKEN:-local-demo-only-finance-token}

proposal=$(curl -fsS "$api/proposals" -H "Authorization: Bearer $analyst" \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"archive-01","action_id":"AE-103-A"}')
echo "$proposal"
id=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])' <<< "$proposal")

for token in "$security" "$finance"
do
  curl -fsS "$api/proposals/$id/review" -H "Authorization: Bearer $token" \
    -H 'Content-Type: application/json' -d '{"decision":"approve"}'
  echo
done
curl -fsS "$api/cases/AE-103" -H "Authorization: Bearer $analyst"
curl -fsS "$api/audit" -H "Authorization: Bearer $analyst"
```

On the first run the analyst receives a pending proposal. The first
approval leaves `effect` empty. The second records `applied`, advances the
case to revision 2 and returns `effect.simulated = true`. The net estimate
adds 30-day cloud savings and avoided exposure, then subtracts the
one-time cost and lost margin. All four amounts use integer USD cents.

## API reference

Every protected request uses `Authorization: Bearer <token>`. Clients
cannot supply their role, price, required reviewers, blocked status or
effect. The server takes those fields from credentials and the snapshot.

| Method and route | Access | Request or result |
| --- | --- | --- |
| `GET /healthz` | Public | Verifies the database and policy are ready |
| `GET /v1/snapshot` | Public | Synthetic input, action catalog and suggested plan |
| `GET /v1/cases/{case_id}` | Any role | Current revision and applied action ID |
| `POST /v1/cases/{case_id}/refresh` | Analyst | `{"expected_revision":1}` simulates changed evidence and invalidates pending proposals |
| `POST /v1/proposals` | Analyst | `{"request_id":"archive-01","action_id":"AE-103-A"}` |
| `POST /v1/proposals/{id}/review` | Assigned reviewer | `{"decision":"approve"}` or `{"decision":"reject"}` |
| `GET /v1/proposals` | Any role | Proposals with votes, status, deadlines and any effect |
| `GET /v1/audit` | Any role | Ordered events with actor, case revision, proposal ID and details |

Successful calls return HTTP 200. A missing or unknown credential returns
401. Policy refusal returns 403, unknown resources 404, conflicting state
409 and invalid input 422. If OPA cannot return a decision or storage
fails, the operation returns 503. Retry an uncertain submission with the
same request ID.

## What happens when choices conflict

- **Submission.** A request ID contains 1–96 letters, digits, hyphens or
  underscores. Reusing it for the same action returns the current record.
  A different action under that ID produces a conflict. Only one proposal
  per action can be pending. Alternatives can wait for review together.
- **Voting.** OPA checks that each reviewer holds an assigned role. Votes
  can arrive in either order. Repeating a vote is safe. Changing an
  existing vote produces a conflict. A single rejection closes the
  proposal without changing the case.
- **Expiry.** PostgreSQL checks its clock again after the policy request.
  Pending proposals expire after 24 hours. The next case access or list
  request records the expiration, so no background scheduler is required.
- **Revision changes.** A refresh, a changed case in a new snapshot or an
  applied alternative makes open proposals stale. A new decision needs a
  new request ID. A resolved case remains closed. Run all replicas with
  the same snapshot.
- **Final approval.** A row lock serializes decisions per case. A partial
  unique index permits only one applied proposal per case. Recording
  the vote, simulated effect, revision change, competing closures and
  audit events is one transaction. If any write fails, all roll back.

The planner suggests a portfolio within its budget. The review API evaluates
individual remedies and does not reserve or spend a shared budget. Role
tokens distinguish the three demo roles. They cannot verify that different
people hold those credentials. The audit records describe application
events and remain writable by the database owner.

## Run the checks without Compose

Install `requirements-dev.txt` in a Python 3.12 environment. Start OPA 1.x
with the policy in one terminal.

```sh
opa test policy -v
opa run --server --addr=127.0.0.1:8181 --disable-telemetry policy/workflow.rego
```

In a second terminal, set `DATABASE_URL` to an isolated PostgreSQL database
where the test role can create schemas. The tests generate temporary role
tokens and remove each test schema after use.

```sh
export OPA_URL=http://127.0.0.1:8181
python -m pytest -q tests/test_workflow.py
```

To run the API outside Compose, also supply `AEGIS_ANALYST_TOKEN`,
`AEGIS_SECURITY_TOKEN` and `AEGIS_FINANCE_TOKEN`. Use three distinct values
of at least 24 printable ASCII characters without spaces. Start
`python -m uvicorn aegis.api:app --port 8080`, then run
`python scripts/workflow-smoke.py` against a fresh lab.
