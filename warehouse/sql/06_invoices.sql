-- One invoice control per provider and calendar month. Start and end months
-- include only the dates in the observed window.
CREATE VIEW invoices AS
WITH bill AS (
    SELECT
        toStartOfMonth(day) AS month, cloud, sum(cost_cents) AS invoice_cents
    FROM controls GROUP BY month, cloud
), ledger AS (
    SELECT
        month, cloud,
        sum(billed_cents) AS spend_cents,
        sum(contributed_cents) AS pool_cents,
        sum(allocated_cents) AS distributed_cents,
        sum(showback_cents) AS showback_cents
    FROM allocations GROUP BY month, cloud
)
SELECT
    month, cloud, invoice_cents, spend_cents, pool_cents, distributed_cents, showback_cents,
    spend_cents - invoice_cents AS invoice_gap_cents,
    showback_cents - spend_cents AS allocation_gap_cents
FROM ledger
FULL OUTER JOIN bill USING (month, cloud)
