"""PostgreSQL operations. All writers lock the case before modifying its proposals."""

from pathlib import Path

from psycopg.types.json import Jsonb


def audit(db, actor, event, case, proposal_id=None, **details):
    db.execute(
        """INSERT INTO wf_audit (actor, event, case_id, revision, proposal_id, details)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (actor, event, case["case_id"], case["revision"], proposal_id, Jsonb(details)),
    )


def close_pending(db, case_id, status):
    """Publish one event for each affected proposal in the same transaction."""
    db.execute(
        """WITH changed AS (
             UPDATE wf_proposals SET status = %s
             WHERE case_id = %s AND status = 'pending'
             AND (%s = 'stale' OR expires_at <= clock_timestamp())
             RETURNING id, case_id, revision, status
           )
           INSERT INTO wf_audit (actor, event, case_id, revision, proposal_id)
           SELECT 'system', status, case_id, revision, id FROM changed""",
        (status, case_id, status),
    )


def lock_case(db, case_id):
    case = db.execute("SELECT * FROM wf_cases WHERE case_id = %s FOR UPDATE", (case_id,)).fetchone()
    close_pending(db, case_id, "expired")
    return case


def expire_due(db):
    # Lock in a stable order for list requests that touch multiple cases.
    due = db.execute(
        """SELECT DISTINCT case_id FROM wf_proposals
           WHERE status = 'pending' AND expires_at <= clock_timestamp() ORDER BY case_id"""
    ).fetchall()
    for row in due:
        lock_case(db, row["case_id"])


def advance(db, case, actor, event, *, catalog_hash=None, applied=None):
    """Compare and swap the case revision, then retire competing decisions."""
    current = db.execute(
        """UPDATE wf_cases
           SET revision = revision + 1, applied_action = %s,
               catalog_hash = COALESCE(%s, catalog_hash)
           WHERE case_id = %s AND revision = %s AND applied_action IS NULL
           RETURNING *""",
        (
            applied["action_id"] if applied else None,
            catalog_hash,
            case["case_id"],
            case["revision"],
        ),
    ).fetchone()
    if not current:
        raise RuntimeError("Case revision changed while locked")
    close_pending(db, case["case_id"], "stale")
    if applied:
        audit(db, actor, event, current, applied["id"], **applied["effect"])
    else:
        audit(db, actor, event, current, previous_revision=case["revision"])
    return current


def initialize(db, hashes):
    db.execute("SELECT pg_advisory_xact_lock(1466721841)")
    db.execute(Path(__file__).with_name("workflow.sql").read_text())
    existing = db.execute("SELECT case_id FROM wf_cases WHERE applied_action IS NULL")
    unresolved = {row["case_id"] for row in existing}
    # A retired case must also invalidate proposals on a replica that still
    # serves the previous snapshot. No SHA-256 digest is the empty string.
    for case_id in sorted(unresolved | hashes.keys()):
        digest = hashes.get(case_id, "")
        db.execute(
            """INSERT INTO wf_cases (case_id, catalog_hash)
               VALUES (%s, %s) ON CONFLICT DO NOTHING""",
            (case_id, digest),
        )
        case = lock_case(db, case_id)
        if case["catalog_hash"] != digest and not case["applied_action"]:
            advance(db, case, "system", "snapshot_changed", catalog_hash=digest)


def create(db, case, actor, request_id, action):
    proposal = db.execute(
        """INSERT INTO wf_proposals
           (request_id, case_id, revision, action_id, submitted_by, required)
           VALUES (%s, %s, %s, %s, %s, %s)
           RETURNING *""",
        (
            request_id,
            case["case_id"],
            case["revision"],
            action["id"],
            actor,
            action["approvals"],
        ),
    ).fetchone()
    audit(
        db,
        actor,
        "submitted",
        case,
        proposal["id"],
        request_id=request_id,
        action_id=action["id"],
        required=action["approvals"],
        net_cents=action["net"],
    )
    return proposal


def record_vote(db, case, proposal, action, actor, decision, complete):
    votes = {**proposal["votes"], actor: decision}
    status = "rejected" if decision == "reject" else "pending"
    effect = None
    if complete:
        status = "applied"
        effect = {
            "simulated": True,
            "action_id": action["id"],
            "cost_cents": action["cost"],
            "savings_cents": action["savings"],
            "avoided_cents": action["avoided"],
            "downside_cents": action["downside"],
            "net_cents": action["net"],
        }

    # Time can pass during the remote policy call. Check the DB clock again.
    result = db.execute(
        """UPDATE wf_proposals SET votes = %s, status = %s, effect = %s
           WHERE id = %s AND status = 'pending' AND expires_at > clock_timestamp()
           RETURNING *""",
        (Jsonb(votes), status, Jsonb(effect) if effect else None, proposal["id"]),
    ).fetchone()
    if not result:
        close_pending(db, case["case_id"], "expired")
        return None
    audit(db, actor, "approved" if decision == "approve" else "rejected", case, proposal["id"])
    if complete:
        advance(db, case, actor, "applied", applied=result)
    return result
