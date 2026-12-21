-- Validate before collapsing identical deliveries. Preserve conflicting payloads
-- so that the quality gate can detect them rather than choosing a winner.
CREATE VIEW charges AS
SELECT DISTINCT
    event_id, workload, cloud, account, region, service, day, hour,
    cost_cents, revenue_cents, units
FROM landing
WHERE valid
