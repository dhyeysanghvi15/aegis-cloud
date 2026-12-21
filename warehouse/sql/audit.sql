-- At this grain, two opposing errors cannot hide in the same monthly total.
WITH mismatches AS (
    SELECT d.workload
    FROM daily AS d
    FULL OUTER JOIN controls AS c
        ON d.workload = c.workload AND d.day = c.day
    WHERE d.events != 24 OR d.distinct_hours != 24
       OR d.spend != c.cost_cents OR d.revenue != c.revenue_cents
       OR d.usage_units != c.units OR d.cloud != c.cloud
       OR d.account != c.account OR d.service != c.service OR d.region != c.region
)
SELECT
    (SELECT count() FROM landing) AS received,
    (SELECT countIf(NOT valid) FROM landing) AS rejected,
    (SELECT count() FROM charges) AS unique_events,
    received - rejected - unique_events AS duplicates,
    (SELECT count() - uniqExact(event_id) FROM charges) AS conflicting_payloads,
    (SELECT count() FROM mismatches) AS daily_mismatches,
    (SELECT count() FROM allocations WHERE allocated_cents < 0 OR showback_cents < 0) AS invalid_allocations,
    (SELECT count() FROM invoices WHERE invoice_gap_cents != 0
        OR allocation_gap_cents != 0 OR pool_cents != distributed_cents) AS invoice_failures,
    (SELECT count() FROM margin_bridge WHERE gap_cents != 0) AS margin_failures
