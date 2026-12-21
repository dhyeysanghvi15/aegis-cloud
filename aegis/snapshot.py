"""Correlate a reconciled billing window with a change and access timeline."""

from datetime import datetime, timedelta, timezone

from .charges import DAYS, END, SIZE, charges, deliveries, identity
from .forecast import analyze
from .planner import optimize
from .scenarios import SCENARIOS


def reconcile(rows=None):
    """An exact, order-independent check against the synthetic source ledger.

    Stream mode also checks database contents, including every non-key field.
    Delivery counters always describe a single source pass.
    """
    expected = {r["event_id"]: r for r in charges()}
    if len(expected) != SIZE:
        raise ValueError("Fixture has conflicting identities")
    seen = set()
    counts = dict(received=0, unique=0, duplicates=0, rejected=0)
    for row in deliveries():
        counts["received"] += 1
        if row["cost_cents"] < 0:
            counts["rejected"] += 1
            continue
        key = row["event_id"]
        if row != expected.get(key):
            raise ValueError(f"Source mismatch {key}")
        if key in seen:
            counts["duplicates"] += 1
        else:
            seen.add(key)
            counts["unique"] += 1
    if len(seen) != SIZE:
        raise ValueError("Source incomplete")
    if rows is not None:
        rows = list(rows)
        seen.clear()
        for row in rows:
            key = row["event_id"]
            if key in seen or row != expected.get(key):
                raise ValueError(f"Unexpected ledger entry {key}")
            seen.add(key)
        if len(seen) != SIZE:
            raise ValueError(f"Ledger incomplete: {len(seen)} of {SIZE} rows")
    daily = {}
    for row in rows if rows is not None else expected.values():
        day = row["day"]
        totals = daily.setdefault(row["workload"], {}).setdefault(
            day, dict(day=day, cost_cents=0, revenue_cents=0, units=0)
        )
        for field in ("cost_cents", "revenue_cents", "units"):
            totals[field] += row[field]
    return counts, daily


def classify(signals, analysis, exposure):
    """Business priority, separate from the statistical cost anomaly."""
    access = "Privilege change" in signals and bool(
        signals & {"Unowned capacity", "External access", "Session active"}
    )
    audit_gap = "Evidence missing" in signals
    campaign = {"Approved launch", "Paid growth", "Healthy service"} <= signals
    if access:
        verdict, floor = "Contain", 76
    elif audit_gap:
        verdict, floor = "Investigate", 64
    elif campaign and analysis["unit_cost_delta_bps"] <= 0:
        verdict, floor = "Monitor", 4
    elif "Pending orders" in signals or "Retention hold" in signals:
        verdict, floor = "Investigate", 44
    elif analysis["rate_effect"] > 0 and analysis["anomaly_score"] >= 50:
        verdict, floor = "Optimize", 28
    else:
        verdict, floor = "Monitor", 8
    # Score is a prioritization rubric, not the probability of a breach.
    weight = min(17, exposure // 500000)
    unit = min(14, max(0, analysis["unit_cost_delta_bps"]) // 500)
    impact = (
        10
        if signals & {"Critical service", "Restricted data", "Conversion loss", "Pending orders"}
        else 0
    )
    risk = min(99, floor + weight + unit + impact)
    severity = (
        "Critical" if risk >= 85 else "High" if risk >= 60 else "Medium" if risk >= 32 else "Low"
    )
    return verdict, risk, severity


def bps(value, rate):
    return (value * rate + 5000) // 10000


def make_case(i, scenario, history):
    key = f"AE-{101 + i}"
    analysis = analyze(history)
    projected = sum(f["expected"] for f in analysis["forecast"])
    exposure = bps(scenario.consequence_usd * 100, scenario.likelihood_bps)
    signals = {t[1] for t in scenario.evidence}
    verdict, risk, severity = classify(signals, analysis, exposure)
    evidence = []
    # The evidence records are synthetic normalized observations. All timestamps
    # fall within the same analysis window as the hourly billing data.
    start = datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc) + timedelta(minutes=i * 37)
    for (source, signal, detail), minute in zip(scenario.evidence, (0, 53, 194), strict=True):
        at = (start + timedelta(minutes=minute)).isoformat().replace("+00:00", "Z")
        evidence.append(dict(at=at, source=source, signal=signal, detail=detail))
    actions = []
    for n, o in enumerate(scenario.options):
        roles = []
        if verdict in ("Contain", "Investigate") or o.mitigation_bps >= 5000:
            roles.append("security")
        if not roles or o.expense_usd >= 5000 or o.disruption_usd >= 2000:
            roles.append("finance")
        savings, avoided = bps(projected, o.saving_bps), bps(exposure, o.mitigation_bps)
        cost, downside = o.expense_usd * 100, o.disruption_usd * 100
        actions.append(
            dict(
                id=f"{key}-{chr(65 + n)}",
                title=o.title,
                detail=o.detail,
                effort=o.days,
                cost=cost,
                savings=savings,
                avoided=avoided,
                downside=downside,
                net=savings + avoided - cost - downside,
                approvals=roles,
                blocked=o.blocked,
            )
        )
    return dict(
        id=key,
        **identity(i),
        title=scenario.title,
        category=scenario.category,
        summary=scenario.summary,
        risk=risk,
        severity=severity,
        verdict=verdict,
        evidence=evidence,
        history=history,
        analysis=analysis,
        exposure=exposure,
        actions=actions,
    )


def build(rows=None):
    quality, daily = reconcile(rows)
    cases = []
    for i, scenario in enumerate(SCENARIOS):
        by_day = daily[identity(i)["workload"]]
        if len(by_day) != DAYS:
            raise ValueError("Insufficient daily history")
        cases.append(make_case(i, scenario, [by_day[k] for k in sorted(by_day)]))
    return dict(
        schema=1,
        as_of=END.isoformat(),
        currency="USD",
        quality=quality,
        cases=cases,
        plan=optimize(cases),
    )
