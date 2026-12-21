CREATE VIEW daily AS
SELECT
    workload, cloud, account, region, service, day,
    count() AS events,
    uniqExact(hour) AS distinct_hours,
    sum(cost_cents) AS spend,
    sum(revenue_cents) AS revenue,
    sum(units) AS usage_units
FROM charges
GROUP BY workload, cloud, account, region, service, day
