-- Scenario: put 5% of each account's bill into a shared pool, then allocate
-- that pool within each cloud and UTC month by usage. Reassign existing spend.
CREATE VIEW allocations AS
WITH monthly AS (
    SELECT
        toStartOfMonth(day) AS month, cloud, account,
        sum(spend) AS billed_cents,
        sum(usage_units) AS weight,
        intDiv(billed_cents, 20) AS contributed_cents
    FROM daily
    GROUP BY month, cloud, account
), pools AS (
    SELECT *,
        sum(contributed_cents) OVER bucket AS pool,
        sum(weight) OVER bucket AS total_weight
    FROM monthly
    WINDOW bucket AS (PARTITION BY month, cloud)
), shares AS (
    SELECT *,
        toInt128(pool) * weight AS numerator,
        toInt64(intDiv(numerator, total_weight)) AS floor_share,
        modulo(numerator, total_weight) AS remainder_units
    FROM pools
), fractions AS (
    SELECT *,
        pool - sum(floor_share) OVER (PARTITION BY month, cloud) AS leftover,
        row_number() OVER (
            PARTITION BY month, cloud ORDER BY remainder_units DESC, account
        ) AS priority
    FROM shares
)
SELECT
    month, cloud, account, billed_cents, weight, contributed_cents,
    floor_share + toInt64(priority <= leftover) AS allocated_cents,
    billed_cents - contributed_cents + allocated_cents AS showback_cents
FROM fractions
