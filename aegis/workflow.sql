-- The caller holds one transaction-level initialization lock across all DDL.
CREATE TABLE IF NOT EXISTS wf_cases (
    case_id text PRIMARY KEY,
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    catalog_hash text NOT NULL,
    applied_action text
);

CREATE TABLE IF NOT EXISTS wf_proposals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id text NOT NULL UNIQUE,
    case_id text NOT NULL REFERENCES wf_cases,
    revision integer NOT NULL,
    action_id text NOT NULL,
    submitted_by text NOT NULL CHECK (submitted_by = 'analyst'),
    required text[] NOT NULL CHECK (
        cardinality(required) > 0 AND required <@ ARRAY['security', 'finance']
    ),
    votes jsonb NOT NULL DEFAULT '{}' CHECK (
        jsonb_typeof(votes) = 'object' AND votes - 'finance' - 'security' = '{}'
    ),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','applied','rejected','expired','stale')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '24 hours'),
    effect jsonb,
    CHECK ((status = 'applied') = (effect IS NOT NULL))
);

-- Final backstops, including for concurrent requests handled by different workers.
CREATE UNIQUE INDEX IF NOT EXISTS wf_one_applied
    ON wf_proposals(case_id) WHERE status = 'applied';
CREATE UNIQUE INDEX IF NOT EXISTS wf_one_open_per_action
    ON wf_proposals(case_id, action_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS wf_due
    ON wf_proposals(expires_at) WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS wf_audit (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text NOT NULL,
    event text NOT NULL,
    case_id text NOT NULL REFERENCES wf_cases,
    revision integer NOT NULL,
    proposal_id uuid REFERENCES wf_proposals,
    details jsonb NOT NULL DEFAULT '{}'
);
