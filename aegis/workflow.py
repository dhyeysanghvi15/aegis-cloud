"""Human review of simulated remedies with PostgreSQL and Open Policy Agent."""

import hashlib
import json
import os
import secrets
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from . import workflow_store as store

ROLES = ("analyst", "security", "finance")
bearer = HTTPBearer(auto_error=False)


class Command(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Submission(Command):
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,96}$")
    action_id: str = Field(min_length=1, max_length=96)


class Review(Command):
    decision: Literal["approve", "reject"]


class Refresh(Command):
    expected_revision: int = Field(gt=0)


class Proposal(BaseModel):
    id: UUID
    request_id: str
    case_id: str
    action_id: str
    revision: int
    submitted_by: str
    required: list[str]
    votes: dict[str, str]
    status: Literal["pending", "applied", "rejected", "expired", "stale"]
    created_at: datetime
    expires_at: datetime
    effect: dict | None


class CaseState(BaseModel):
    case_id: str
    revision: int
    applied_action: str | None


class AuditEvent(BaseModel):
    seq: int
    at: datetime
    actor: str
    event: str
    case_id: str
    revision: int
    proposal_id: UUID | None
    details: dict


def credentials():
    tokens = {r: os.environ.get(f"AEGIS_{r.upper()}_TOKEN", "") for r in ROLES}
    if len(set(tokens.values())) != len(ROLES) or any(
        len(t) < 24 or not t.isascii() or not t.isprintable() or " " in t for t in tokens.values()
    ):
        raise RuntimeError(
            "Set three distinct role tokens of at least 24 printable ASCII characters."
        )
    return tokens


def decide(client, operation, role, **facts):
    """No approval or allow defaults on malformed, missing or unreachable policy."""
    try:
        response = client.post(
            "/v1/data/aegis/workflow",
            json={"input": {"operation": operation, "role": role, **facts}},
        )
        response.raise_for_status()
        result = response.json()["result"]
        if type(result["allow"]) is not bool or type(result["complete"]) is not bool:
            raise ValueError
        return result["allow"], result["complete"]
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise HTTPException(503, "Workflow policy unavailable") from None


def issue(code, detail):
    # Returning a response lets audited refusals and expiry markers commit.
    return JSONResponse(status_code=code, content={"detail": detail})


def make_app(snapshot: dict) -> FastAPI:
    catalog = deepcopy(snapshot)
    hashes = {}
    actions = {}
    for case in catalog["cases"]:
        case_id = case["id"]
        if case_id in hashes:
            raise ValueError("Duplicate case ID")
        hashes[case_id] = hashlib.sha256(
            json.dumps(case, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        for action in case["actions"]:
            if action["id"] in actions:
                raise ValueError("Action IDs must be globally unique")
            actions[action["id"]] = (case_id, action)

    def connect():
        return psycopg.connect(app.state.dsn, row_factory=dict_row, connect_timeout=3)

    @asynccontextmanager
    async def lifespan(app):
        app.state.tokens = credentials()
        app.state.dsn = os.environ["DATABASE_URL"]
        with connect() as db:
            store.initialize(db, hashes)
        with httpx.Client(
            base_url=os.environ["OPA_URL"], timeout=2.0, follow_redirects=False, trust_env=False
        ) as client:
            app.state.opa = client
            yield

    app = FastAPI(
        title="Aegis decision workflow",
        version="1.0",
        lifespan=lifespan,
        description="Review synthetic cloud remedies. Effects are estimates in USD cents.",
    )

    def identity(auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if auth:
            for role, token in app.state.tokens.items():
                if secrets.compare_digest(auth.credentials.encode(), token.encode()):
                    return role
        raise HTTPException(
            401, "Valid bearer token required", headers={"WWW-Authenticate": "Bearer"}
        )

    Role = Annotated[str, Depends(identity)]

    def can_list(role: Role):
        if not decide(app.state.opa, "list", role)[0]:
            raise HTTPException(403, "Read access denied")

    def current(db, case_id):
        if case_id not in hashes:
            raise HTTPException(404, "Case not found")
        state = store.lock_case(db, case_id)
        if state["catalog_hash"] != hashes[case_id] and not state["applied_action"]:
            raise HTTPException(409, "Snapshot changed. Reload this API replica.")
        return state

    @app.exception_handler(psycopg.Error)
    async def unavailable(request, error):
        return issue(503, "Workflow storage unavailable")

    @app.get("/healthz")
    def health():
        """Check both the database and the active policy document."""
        with connect() as db:
            db.execute("SELECT 1 FROM wf_cases LIMIT 1")
        if not decide(app.state.opa, "list", "analyst")[0]:
            return issue(503, "Workflow policy not ready")
        return {"status": "ok"}

    @app.get("/v1/snapshot")
    def get_snapshot():
        """Return the public, immutable input to the simulation."""
        return catalog

    @app.get("/v1/cases/{case_id}", response_model=CaseState, dependencies=[Depends(can_list)])
    def get_case(case_id: str):
        """Inspect the current revision and any selected action."""
        with connect() as db:
            return current(db, case_id)

    @app.post("/v1/cases/{case_id}/refresh", response_model=CaseState)
    def refresh(case_id: str, body: Refresh, role: Role):
        """Simulate new evidence and retire pending proposals on this revision."""
        if not decide(app.state.opa, "refresh", role)[0]:
            raise HTTPException(403, "Analyst role required")
        with connect() as db:
            case = current(db, case_id)
            if case["applied_action"] or case["revision"] != body.expected_revision:
                return issue(409, "Case already resolved or revision changed")
            return store.advance(db, case, role, "refreshed")

    @app.get("/v1/proposals", response_model=list[Proposal], dependencies=[Depends(can_list)])
    def proposals():
        """Return proposals from oldest to newest, including terminal decisions."""
        with connect() as db:
            store.expire_due(db)
            return db.execute("SELECT * FROM wf_proposals ORDER BY created_at, id").fetchall()

    @app.get("/v1/audit", response_model=list[AuditEvent], dependencies=[Depends(can_list)])
    def audit():
        """Read the audit trail, including denied submissions and retries."""
        with connect() as db:
            store.expire_due(db)
            return db.execute("SELECT * FROM wf_audit ORDER BY seq").fetchall()

    @app.post("/v1/proposals", response_model=Proposal)
    def submit(body: Submission, role: Role):
        """Propose a catalog action. Reuse the request ID only for exact retries."""
        if body.action_id not in actions:
            raise HTTPException(404, "Action not found")
        case_id, action = actions[body.action_id]
        allowed, _ = decide(
            app.state.opa, "submit", role, required=action["approvals"], blocked=action["blocked"]
        )
        with connect() as db:
            # The same idempotency key may race across two different case locks.
            db.execute("SELECT pg_advisory_xact_lock(4155, hashtext(%s))", (body.request_id,))
            case = current(db, case_id)
            if not allowed:
                reason = action["blocked"] or "Policy denied submission"
                store.audit(db, role, "denied", case, action_id=body.action_id, reason=reason)
                return issue(403, reason)
            prior = db.execute(
                "SELECT * FROM wf_proposals WHERE request_id = %s", (body.request_id,)
            ).fetchone()
            if prior:
                if prior["action_id"] != body.action_id or prior["case_id"] != case_id:
                    return issue(409, "Request ID already used for a different action")
                store.audit(db, role, "replayed", case, prior["id"], operation="submit")
                return prior
            if case["applied_action"]:
                return issue(409, "Case already resolved")
            if db.execute(
                """SELECT 1 FROM wf_proposals
                   WHERE case_id = %s AND action_id = %s AND status = 'pending'""",
                (case_id, body.action_id),
            ).fetchone():
                return issue(409, "Action already pending")
            return store.create(db, case, role, body.request_id, action)

    @app.post("/v1/proposals/{id}/review", response_model=Proposal)
    def review(id: UUID, body: Review, role: Role):
        """Cast one vote for the authenticated role. The final approval applies the simulation."""
        with connect() as db:
            owner = db.execute("SELECT case_id FROM wf_proposals WHERE id = %s", (id,)).fetchone()
            if not owner:
                raise HTTPException(404, "Proposal not found")
            case = current(db, owner["case_id"])
            proposal = db.execute("SELECT * FROM wf_proposals WHERE id = %s", (id,)).fetchone()
            if proposal["status"] in ("expired", "stale"):
                return issue(409, f"Proposal is {proposal['status']}")
            if proposal["action_id"] not in actions:
                return issue(409, "Action retired from the catalog")
            _, action = actions[proposal["action_id"]]
            allowed, complete = decide(
                app.state.opa,
                "review",
                role,
                decision=body.decision,
                submitted_by=proposal["submitted_by"],
                required=proposal["required"],
                votes=proposal["votes"],
                blocked=action["blocked"],
            )
            if not allowed:
                store.audit(db, role, "denied", case, id, operation="review")
                return issue(403, "Independent assigned reviewer required")
            if role in proposal["votes"]:
                if proposal["votes"][role] != body.decision:
                    return issue(409, "Vote already recorded")
                store.audit(db, role, "replayed", case, id, operation="review")
                return proposal
            if (
                proposal["status"] != "pending"
                or proposal["revision"] != case["revision"]
                or case["applied_action"]
            ):
                return issue(409, "Proposal no longer open")
            candidate = {**proposal["votes"], role: body.decision}
            unanimous = all(candidate.get(r) == "approve" for r in proposal["required"])
            if complete != unanimous:
                raise HTTPException(503, "Workflow policy inconsistent with required votes")
            result = store.record_vote(db, case, proposal, action, role, body.decision, complete)
            return result or issue(409, "Proposal expired during review")

    return app
