-- Reconcile realized margin in two adjacent 14-day periods by provider and
-- billing account. Cost increases are negative contributions to margin.
CREATE VIEW margin_bridge AS
WITH
    (SELECT max(day) FROM controls) AS end_day,
    end_day - 13 AS cutoff,
    actual AS (
        SELECT
            cloud, account,
            sumIf(revenue, day < cutoff) AS opening_revenue,
            sumIf(revenue, day >= cutoff) AS closing_revenue,
            sumIf(spend, day < cutoff) AS opening_cost,
            sumIf(spend, day >= cutoff) AS closing_cost
        FROM daily
        WHERE day BETWEEN end_day - 27 AND end_day
        GROUP BY cloud, account
    ),
    forecast AS (
        SELECT cloud, account,
            sum(baseline_cents) AS expected_cost,
            sum(volume_effect) AS volume_cost,
            sum(rate_effect) AS rate_cost
        FROM controls
        WHERE day BETWEEN cutoff AND end_day
        GROUP BY cloud, account
    )
SELECT
    cloud, account,
    opening_revenue - opening_cost AS opening_margin_cents,
    closing_revenue - opening_revenue AS revenue_delta_cents,
    opening_cost - expected_cost AS baseline_shift_cents,
    -volume_cost AS volume_impact_cents,
    -rate_cost AS rate_impact_cents,
    closing_revenue - closing_cost AS closing_margin_cents,
    closing_margin_cents - (opening_margin_cents + revenue_delta_cents
        + baseline_shift_cents + volume_impact_cents + rate_impact_cents) AS gap_cents
FROM actual
INNER JOIN forecast USING (cloud, account)
