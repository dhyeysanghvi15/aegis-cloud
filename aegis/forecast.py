"""Per-workload cost forecasts and volume-first attribution. See docs/forecast.md."""

from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from statistics import median

import numpy as np
from sklearn.linear_model import Ridge

HISTORY = 120
WINDOW = 14
HORIZON = 30
WEEK = 7
FIELDS = {"day", "cost_cents", "revenue_cents", "units"}


def _validate(history: list[dict]) -> date:
    if not isinstance(history, list) or len(history) != HISTORY:
        raise ValueError(f"expected {HISTORY} daily entries")
    previous = None
    for i, row in enumerate(history):
        if not isinstance(row, dict) or row.keys() != FIELDS:
            raise ValueError(f"row {i}: expected exactly {sorted(FIELDS)}")
        try:
            day = date.fromisoformat(row["day"])
        except (ValueError, TypeError) as exc:
            raise ValueError(f"row {i}: expected YYYY-MM-DD") from exc
        if day.isoformat() != row["day"] or (previous and (day - previous).days != 1):
            raise ValueError(f"row {i}: expected consecutive YYYY-MM-DD dates")
        previous = day
        for field in ("cost_cents", "revenue_cents", "units"):
            value = row[field]
            minimum = 1 if field == "units" else 0
            if type(value) is not int or not minimum <= value < 2**53:
                raise ValueError(f"row {i}: {field} must be an integer in [{minimum}, 2^53)")
    if day > date.max - timedelta(days=HORIZON):
        raise ValueError("forecast dates exceed the calendar")
    return day


def _ratio(numerator: int, denominator: int) -> int:
    """Round a signed rational to nearest integer, with ties away from zero."""
    magnitude = (abs(numerator) + denominator // 2) // denominator
    return -magnitude if numerator < 0 else magnitude


@dataclass(frozen=True)
class _Projection:
    baseline: list[int]
    baseline_units: int
    forecast: list[int]
    level: Fraction

    def radius_at_level(self, radius: int) -> int:
        # Allow larger absolute errors when the workload scales up. Retain
        # at least the historical error floor if activity falls.
        return max(radius, _ratio(radius * self.level.numerator, self.level.denominator))


def _project(costs: list[int], units: list[int]) -> _Projection:
    """Fit through the day preceding the incident window at this forecast origin."""
    origin = len(costs)
    cutoff = origin - WINDOW
    # Index modulo seven maps to weekday since dates are consecutive. Each
    # target gets its own coefficients. No observed future units are required.
    days = np.arange(origin + HORIZON)
    features = np.column_stack((days / WEEK, np.eye(WEEK)[days % WEEK]))
    targets = np.column_stack((costs[:cutoff], units[:cutoff]))
    model = Ridge(alpha=0.1, solver="cholesky").fit(features[:cutoff], targets)
    # Suppress floating-point solver noise around half-cent ties.
    fitted = model.predict(features).round(5)
    baseline = [max(0, round(float(c))) for c in fitted[:, 0]]
    baseline_units = sum(max(1, round(float(u))) for u in fitted[cutoff:origin, 1])

    # The scenario continues a persistent level shift. The normal baseline
    # remains frozen even if recent spending is far above normal.
    recent = range(origin - WEEK, origin)
    if all(baseline[i] for i in recent):
        level = median(Fraction(costs[i], baseline[i]) for i in recent)
        future = [_ratio(c * level.numerator, level.denominator) for c in baseline[origin:]]
    else:
        # A zero baseline has no defined relative change.
        level = Fraction(1)
        shift = median(costs[i] - baseline[i] for i in recent)
        future = [max(0, c + shift) for c in baseline[origin:]]
    return _Projection(baseline[:origin], baseline_units, future, level)


def _backtest(costs: list[int], units: list[int]) -> tuple[int, int, int]:
    """Replay two non-overlapping 30-day targets before the incident window."""
    errors = []
    naive_error = actual_total = 0
    for origin in (len(costs) - 2 * HORIZON, len(costs) - HORIZON):
        predicted = _project(costs[:origin], units[:origin]).forecast
        for offset, estimate in enumerate(predicted):
            actual = costs[origin + offset]
            naive = costs[origin - WEEK + offset % WEEK]
            errors.append(abs(actual - estimate))
            naive_error += abs(actual - naive)
            actual_total += actual
    denominator = max(1, actual_total)
    # One-based ceil(0.90 * (n + 1)), a conservative empirical order statistic.
    rank = (9 * (len(errors) + 1) + 9) // 10
    radius = max(1, sorted(errors)[rank - 1])
    return (
        _ratio(10000 * sum(errors), denominator),
        _ratio(10000 * naive_error, denominator),
        radius,
    )


def analyze(history: list[dict]) -> dict:
    """Analyze 120 consecutive UTC dates for one workload, returning JSON-safe integers."""
    end = _validate(history)
    costs = [row["cost_cents"] for row in history]
    units = [row["units"] for row in history]
    wape, naive_wape, radius = _backtest(costs[:-WINDOW], units[:-WINDOW])
    projection = _project(costs, units)
    width = projection.radius_at_level(radius)

    base_cost = sum(projection.baseline[-WINDOW:])
    base_units = projection.baseline_units
    actual_cost = sum(costs[-WINDOW:])
    actual_units = sum(units[-WINDOW:])
    delta = actual_cost - base_cost
    volume = _ratio(base_cost * (actual_units - base_units), base_units)
    # Apply the rate change to actual volume and absorb any rounding penny.
    rate = delta - volume
    rate_bps = (
        _ratio(
            10000 * (actual_cost * base_units - base_cost * actual_units),
            base_cost * actual_units,
        )
        if base_cost
        else 0
    )
    excess = max(0, delta)
    return {
        "baseline": projection.baseline,
        "forecast": [
            {
                "day": (end + timedelta(days=i)).isoformat(),
                "expected": expected,
                "low": max(0, expected - width),
                "high": expected + width,
            }
            for i, expected in enumerate(projection.forecast, start=1)
        ],
        "wape_bps": wape,
        "naive_wape_bps": naive_wape,
        "model": "Weekday + trend ridge",
        "anomaly_score": _ratio(100 * excess, excess + WINDOW * radius),
        "volume_effect": volume,
        "rate_effect": rate,
        "unit_cost_delta_bps": rate_bps,
    }
