CREATE TABLE landing (
    event_id String,
    workload String,
    cloud LowCardinality(String),
    account String,
    region LowCardinality(String),
    service LowCardinality(String),
    day Date,
    hour Int64,
    cost_cents Int64,
    revenue_cents Int64,
    units Int64,
    valid UInt8 MATERIALIZED (
        hour BETWEEN 0 AND 23
        AND event_id = concat(workload, ':', toString(day), ':', leftPad(toString(hour), 2, '0'))
        AND cloud IN ('AWS', 'Azure')
        AND notEmpty(workload) AND notEmpty(account) AND notEmpty(service) AND notEmpty(region)
        AND cost_cents >= 0 AND revenue_cents >= 0 AND units > 0
    )
) ENGINE = MergeTree ORDER BY (day, workload, hour)
