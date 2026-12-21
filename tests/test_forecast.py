"""Independent synthetic histories and a reproducible replay of the lab corpus."""

import json
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta

import pytest

from aegis.charges import charges
from aegis.forecast import _project, analyze


def history(cost=10000, units=100, start=date(2026, 8, 23)):
    return [
        {
            "day": (start + timedelta(days=i)).isoformat(),
            "cost_cents": cost,
            "revenue_cents": 40000,
            "units": units,
        }
        for i in range(120)
    ]


def test_seasonal_trend_beats_repeating_last_week_and_preserves_input():
    rows = history()
    for i, row in enumerate(rows):
        row["cost_cents"] += i * 10 + i % 7 * 180
    before = deepcopy(rows)
    result = analyze(rows)
    assert rows == before
    assert result["wape_bps"] < result["naive_wape_bps"]
    assert len(result["baseline"]) == 120
    assert len(result["forecast"]) == 30
    assert result["forecast"][0]["day"] == "2026-12-21"
    assert result["forecast"][-1]["day"] == "2027-01-19"
    for day in result["forecast"]:
        assert 0 <= day["low"] <= day["expected"] <= day["high"]
        assert all(type(day[k]) is int for k in ("low", "expected", "high"))
    assert json.loads(json.dumps(result)) == analyze(rows)


def test_stationary_week_can_favor_naive():
    rows = history()
    for i, row in enumerate(rows):
        row["cost_cents"] += i % 7 * 500
    report = analyze(rows)
    assert report["naive_wape_bps"] == 0 < report["wape_bps"]


def test_incident_cannot_change_counterfactual_or_backtest():
    rows = history()
    normal = analyze(rows)
    for row in rows[-14:]:
        row.update(cost_cents=30000, revenue_cents=1, units=200)
    shock = analyze(rows)
    for field in ("baseline", "wape_bps", "naive_wape_bps"):
        assert shock[field] == normal[field]
    assert {day["expected"] for day in shock["forecast"]} == {30000}
    assert normal["anomaly_score"] == 0 < shock["anomaly_score"] <= 100


def test_transient_spikes_do_not_move_the_weekly_median():
    rows = history()
    for row in rows[-3:]:
        row["cost_cents"] *= 10
    assert {d["expected"] for d in analyze(rows)["forecast"]} == {10000}
    rows[-4]["cost_cents"] *= 10
    assert {d["expected"] for d in analyze(rows)["forecast"]} == {100000}


def test_forward_error_and_calibration_order_statistic():
    rows = history(cost=1000)
    # Only the final 30 validation targets change. An origin that peeked at
    # the answers or refreshed its weekly comparator would miss this sum.
    for i, row in enumerate(rows[76:106], start=1):
        row["cost_cents"] += i
    report = analyze(rows)
    assert report["wape_bps"] == report["naive_wape_bps"] == round(10000 * 465 / 60465)
    # 30 zero errors followed by 1..30. Rank 55 is 25 cents.
    assert {d["high"] - d["expected"] for d in report["forecast"]} == {25}


@pytest.mark.parametrize(
    "units,cost,volume,rate,bps",
    [
        (150, 15000, 70000, 0, 0),
        (100, 12500, 0, 35000, 2500),
        (150, 18000, 70000, 42000, 2000),
        (75, 9000, -35000, 21000, 2000),
        (125, 10000, 35000, -35000, -2000),
    ],
)
def test_volume_first_attribution(units, cost, volume, rate, bps):
    rows = history()
    for row in rows[-14:]:
        row.update(cost_cents=cost, units=units)
    report = analyze(rows)
    assert report["volume_effect"] == volume
    assert report["rate_effect"] == rate
    assert report["unit_cost_delta_bps"] == bps
    assert volume + rate == cost * 14 - sum(report["baseline"][-14:])
    if cost <= 10000:
        assert report["anomaly_score"] == 0


@pytest.mark.parametrize("change,volume", [(3, 13), (-3, -13)])
def test_half_cent_rounding_still_reconciles(change, volume):
    rows = history(cost=25, units=6)
    rows[-1]["units"] += change
    report = analyze(rows)
    assert report["volume_effect"] == volume
    assert report["rate_effect"] == -volume


def test_zero_spend_and_new_charges_have_defined_outputs():
    rows = history(cost=0)
    report = analyze(rows)
    assert report["wape_bps"] == report["naive_wape_bps"] == 0
    assert all(f["expected"] == f["low"] == 0 for f in report["forecast"])
    for row in rows[-14:]:
        row["cost_cents"] = 400
    new = analyze(rows)
    assert new["unit_cost_delta_bps"] == new["volume_effect"] == 0
    assert new["rate_effect"] == 5600
    assert all(f["expected"] == 400 for f in new["forecast"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("day", "20260823"),
        ("day", "2026-08-23 "),
        ("day", "2026-02-29"),
        ("day", None),
        ("cost_cents", True),
        ("cost_cents", 1.0),
        ("cost_cents", -1),
        ("units", 0),
        ("units", 2**53),
        ("revenue_cents", -1),
        ("extra", 0),
    ],
)
def test_rejects_invalid_daily_observations(field, value):
    rows = history()
    rows[0][field] = value
    with pytest.raises(ValueError, match="row 0"):
        analyze(rows)


def test_rejects_truncated_gapped_or_unforecastable_histories():
    rows = history()
    with pytest.raises(ValueError, match="120"):
        analyze(rows[:-1])
    rows[89]["day"] = rows[90]["day"]
    with pytest.raises(ValueError, match="consecutive"):
        analyze(rows)
    with pytest.raises(ValueError, match="calendar"):
        analyze(history(start=date(9999, 9, 1)))


def test_lab_replay():
    """Reproduce the pooled WAPEs and check band coverage on an unseen window."""
    data = defaultdict(dict)
    for row in charges():
        day = data[row["workload"]].setdefault(
            row["day"], {"day": row["day"], "cost_cents": 0, "units": 0, "revenue_cents": 0}
        )
        for field in ("cost_cents", "units", "revenue_cents"):
            day[field] += row[field]
    observed = model = naive = hits = wins = 0
    assert len(data) == 12
    for workload, daily in sorted(data.items()):
        rows = [daily[k] for k in sorted(daily)]
        report = analyze(rows)
        costs = [d["cost_cents"] for d in rows]
        units = [d["units"] for d in rows]
        observed += sum(costs[46:106])
        first = _project(costs[:46], units[:46])
        errors = [abs(costs[46 + i] - pred) for i, pred in enumerate(first.forecast)]
        # Calibrate on fold one only. Commit the next width before scoring fold two.
        second = _project(costs[:76], units[:76])
        width = second.radius_at_level(max(1, sorted(errors)[27]))
        later = [abs(costs[76 + i] - pred) for i, pred in enumerate(second.forecast)]
        inside = sum(error <= width for error in later)
        hits += inside
        model += sum(errors) + sum(later)
        for origin in (46, 76):
            week = costs[origin - 7 : origin]
            naive += sum(abs(costs[origin + i] - week[i % 7]) for i in range(30))
        wins += report["wape_bps"] < report["naive_wape_bps"]
        delta = sum(costs[-14:]) - sum(report["baseline"][-14:])
        assert report["volume_effect"] + report["rate_effect"] == delta
        print(workload, report["wape_bps"], report["naive_wape_bps"], f"{inside}/30")
    print(f"Model {model / observed:.4%}, naive {naive / observed:.4%}, wins {wins}/12")
    print(f"Coverage {hits}/360, {observed=}, {model=}, {naive=}")
    assert model < naive
