-- The Python snapshot supplies an independent daily ledger and forecast components.
CREATE TABLE controls (
    workload String,
    cloud String,
    account String,
    region String,
    service String,
    day Date,
    cost_cents Int64,
    revenue_cents Int64,
    units Int64,
    baseline_cents Int64,
    volume_effect Int64,
    rate_effect Int64
) ENGINE = Memory
