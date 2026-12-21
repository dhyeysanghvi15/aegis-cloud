"""HTTP integration tests. Each test owns a fresh PostgreSQL schema and uses real OPA."""

import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from aegis.workflow import ROLES, credentials, make_app

TOKENS = {role: uuid4().hex for role in ROLES}
AUTH = {role: {"Authorization": f"Bearer {token}"} for role, token in TOKENS.items()}


def action(key, roles, blocked=None):
    return {
        "id": key,
        "approvals": roles,
        "blocked": blocked,
        "cost": 100,
        "savings": 400,
        "avoided": 50,
        "downside": 30,
        "net": 320,
    }


CATALOG = {
    "cases": [
        {
            "id": "AE-101",
            "actions": [
                action("A", ["security", "finance"]),
                action("B", ["security"]),
                action("C", ["finance"]),
                action("D", ["security"], "Evidence on hold"),
            ],
        },
        {"id": "AE-102", "actions": [action("E", ["security"])]},
    ]
}


@pytest.fixture
def client(monkeypatch):
    if not os.getenv("DATABASE_URL") or not os.getenv("OPA_URL"):
        pytest.skip("Set DATABASE_URL and OPA_URL for workflow integration tests")
    schema = f"wf_test_{uuid4().hex}"
    base = os.environ["DATABASE_URL"]
    for role, token in TOKENS.items():
        monkeypatch.setenv(f"AEGIS_{role.upper()}_TOKEN", token)
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
        monkeypatch.setenv("DATABASE_URL", make_conninfo(base, options=f"-csearch_path={schema}"))
        try:
            with TestClient(make_app(CATALOG)) as lab:
                yield lab
        finally:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


def submit(client, action="A", key="test", role="analyst"):
    return client.post(
        "/v1/proposals", headers=AUTH[role], json={"request_id": key, "action_id": action}
    )


def vote(client, proposal, role, decision="approve"):
    return client.post(
        f"/v1/proposals/{proposal}/review", headers=AUTH[role], json={"decision": decision}
    )


def read(client, name):
    return client.get(f"/v1/{name}", headers=AUTH["analyst"]).raise_for_status().json()


def race(*tasks):
    start = Barrier(len(tasks), timeout=10)

    def run(fn):
        start.wait()
        return fn()

    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        return list(pool.map(run, tasks))


def test_distinct_credentials(monkeypatch):
    for role in ROLES:
        monkeypatch.setenv(f"AEGIS_{role.upper()}_TOKEN", "repeated" * 4)
    with pytest.raises(RuntimeError, match="distinct"):
        credentials()


def test_authority_and_input_boundaries(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/v1/snapshot").json() == CATALOG
    assert client.get("/v1/proposals").status_code == 401
    assert client.get("/v1/audit", headers={"Authorization": "Bearer unknown"}).status_code == 401
    assert submit(client, role="security").status_code == 403
    assert submit(client, "D").status_code == 403
    assert submit(client, "missing").status_code == 404
    forged = {"request_id": "test", "action_id": "A", "approvals": [], "net": 0}
    assert client.post("/v1/proposals", json=forged, headers=AUTH["analyst"]).status_code == 422
    assert read(client, "proposals") == []
    proposal = submit(client, "B").json()["id"]
    assert vote(client, proposal, "finance").status_code == 403
    assert vote(client, proposal, "analyst").status_code == 403
    assert read(client, "proposals")[0]["votes"] == {}
    assert sum(e["event"] == "denied" for e in read(client, "audit")) == 4


def test_quorum_and_idempotency(client):
    proposal = submit(client).json()
    key = proposal["id"]
    assert submit(client).json() == proposal
    assert submit(client, "B").status_code == 409
    assert submit(client, "A", "second").status_code == 409
    partial = vote(client, key, "finance").json()
    assert partial["status"] == "pending" and partial["effect"] is None
    assert vote(client, key, "finance").json() == partial
    assert vote(client, key, "finance", "reject").status_code == 409
    applied = vote(client, key, "security").json()
    assert applied["status"] == "applied" and applied["effect"]["net_cents"] == 320
    assert vote(client, key, "security").json() == submit(client).json() == applied
    assert submit(client, "B", "other").status_code == 409
    assert read(client, "cases/AE-101") == {
        "case_id": "AE-101",
        "revision": 2,
        "applied_action": "A",
    }
    events = [e["event"] for e in read(client, "audit")]
    assert events.count("applied") == 1 and events.count("approved") == 2
    assert events.count("replayed") == 4


def test_rejection_is_final(client):
    key = submit(client).json()["id"]
    vote(client, key, "security")
    rejected = vote(client, key, "finance", "reject").json()
    assert rejected["status"] == "rejected" and rejected["effect"] is None
    assert vote(client, key, "finance", "reject").json() == rejected
    assert vote(client, key, "finance").status_code == 409
    assert read(client, "cases/AE-101")["revision"] == 1
    assert submit(client, "A", "new").json()["status"] == "pending"


def test_expiry_uses_database_time(client):
    key = submit(client).json()["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("UPDATE wf_proposals SET expires_at = clock_timestamp() WHERE id = %s", (key,))
    assert vote(client, key, "security").status_code == 409
    assert read(client, "proposals")[0]["status"] == "expired"
    assert sum(e["event"] == "expired" for e in read(client, "audit")) == 1


def test_refresh_retires_pending_actions(client):
    key = submit(client).json()["id"]
    path = "/v1/cases/AE-101/refresh"
    body = {"expected_revision": 1}
    assert client.post(path, headers=AUTH["finance"], json=body).status_code == 403
    assert client.post(path, headers=AUTH["analyst"], json=body).json()["revision"] == 2
    assert client.post(path, headers=AUTH["analyst"], json=body).status_code == 409
    assert vote(client, key, "security").status_code == 409
    assert submit(client).json()["status"] == "stale"


def test_changed_snapshot_invalidates_old_replica(client):
    key = submit(client).json()["id"]
    retired = submit(client, "E", "retired").json()["id"]
    changed = deepcopy(CATALOG)
    changed["cases"][0]["actions"][0]["approvals"] = ["security"]
    with TestClient(make_app(changed)) as updated:
        assert read(updated, "cases/AE-101")["revision"] == 2
        assert vote(client, key, "security").status_code == 409
        assert read(updated, "proposals")[0]["status"] == "stale"
        assert submit(updated, "A", "new").json()["required"] == ["security"]
        assert read(updated, "cases/AE-102")["revision"] == 1
    changed["cases"].pop()
    with TestClient(make_app(changed)) as latest:
        assert vote(client, retired, "security").status_code == 409
        assert read(latest, "proposals")[1]["status"] == "stale"


def test_concurrent_request_id_is_global(client):
    replies = race(lambda: submit(client, "A"), lambda: submit(client, "E"))
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert len(read(client, "proposals")) == 1


def test_concurrent_quorum_and_duplicate_submissions(client):
    replies = race(*[lambda: submit(client) for _ in range(4)])
    ids = {r.json()["id"] for r in replies}
    assert len(ids) == 1
    key = ids.pop()
    votes = race(lambda: vote(client, key, "finance"), lambda: vote(client, key, "security"))
    assert sorted(r.json()["status"] for r in votes) == ["applied", "pending"]
    assert sum(e["event"] == "applied" for e in read(client, "audit")) == 1


def test_two_actions_compete_for_one_case(client):
    b = submit(client, "B", "b").json()["id"]
    c = submit(client, "C", "c").json()["id"]
    replies = race(lambda: vote(client, b, "security"), lambda: vote(client, c, "finance"))
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert sorted(p["status"] for p in read(client, "proposals")) == ["applied", "stale"]
    assert sum(e["event"] == "applied" for e in read(client, "audit")) == 1


def test_final_audit_failure_rolls_back_every_change(client):
    key = submit(client, "B").json()["id"]
    other = submit(client, "C", "other").json()["id"]
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("ALTER TABLE wf_audit ADD CONSTRAINT test_failure CHECK (event != 'applied')")
    assert vote(client, key, "security").status_code == 503
    assert read(client, "cases/AE-101")["revision"] == 1
    assert all(p["status"] == "pending" and p["votes"] == {} for p in read(client, "proposals"))
    assert all(e["event"] == "submitted" for e in read(client, "audit"))
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("ALTER TABLE wf_audit DROP CONSTRAINT test_failure")
    assert vote(client, other, "finance").json()["status"] == "applied"


def test_missing_policy_document_fails_closed(client, monkeypatch):
    monkeypatch.setenv("OPA_URL", os.environ["OPA_URL"].rstrip("/") + "/missing")
    with TestClient(make_app(CATALOG)) as unconfigured:
        assert unconfigured.get("/healthz").status_code == 503
        assert submit(unconfigured).status_code == 503
    assert read(client, "proposals") == []
