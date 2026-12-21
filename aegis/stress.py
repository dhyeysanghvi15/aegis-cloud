"""Paired loss scenarios for a proposed plan. No cloud or trading integrations."""

from math import ceil
from random import Random
from statistics import mean

from .scenarios import SCENARIOS
from .snapshot import bps


def tail(losses):
    """Empirical nearest-rank VaR and mean of the worst 5% of outcomes."""
    ordered = sorted(losses)
    n = len(ordered)
    return {
        "mean": round(mean(ordered)),
        "p95": ordered[ceil(0.95 * n) - 1],
        "worst_5pct_mean": round(mean(ordered[-ceil(0.05 * n) :])),
        "max": ordered[-1],
    }


def evaluate(snapshot, selected, *, trials=10000, common_bps=3000, seed=41):
    """Model correlated events, holding the marginal probabilities fixed.

    In a common regime, workloads in one cloud share a uniform shock. Outside
    it they draw separately. The same draw drives the two counterfactuals.
    """
    if type(trials) is not int or not 100 <= trials <= 50000:
        raise ValueError("Use 100 to 50,000 trials")
    if type(common_bps) is not int or not 0 <= common_bps <= 10000:
        raise ValueError("Use a regime weight from zero to 10,000 basis points")
    choices = set(selected)
    if len(choices) != len(selected):
        raise ValueError("An action may appear only once")
    drivers = []
    certain = 0
    for case in snapshot["cases"]:
        i = int(case["workload"][1:]) - 1
        scenario = SCENARIOS[i]
        matches = [
            (a, o)
            for a, o in zip(case["actions"], scenario.options, strict=True)
            if a["id"] in choices
        ]
        if len(matches) > 1:
            raise ValueError("Select at most one action per case")
        mitigation = 0
        if matches:
            action, option = matches[0]
            if action["blocked"]:
                raise ValueError("A blocked action cannot enter the plan")
            choices.remove(action["id"])
            mitigation = option.mitigation_bps
            certain += action["savings"] - action["cost"] - action["downside"]
        amount = scenario.consequence_usd * 100
        drivers.append((case["cloud"], scenario.likelihood_bps, amount, bps(amount, mitigation)))
    if choices:
        raise ValueError("Unknown action")
    rng = Random(seed)
    base, protected, gain = [], [], []
    for _ in range(trials):
        common = rng.randrange(10000) < common_bps
        shock = {k: rng.randrange(10000) for k in ("AWS", "Azure")}
        loss = avoided = 0
        for cloud, probability, amount, reduction in drivers:
            # Draw in both regimes to couple sensitivity runs with identical seeds.
            independent = rng.randrange(10000)
            if (shock[cloud] if common else independent) < probability:
                loss += amount
                avoided += reduction
        base.append(loss)
        protected.append(loss - avoided)
        gain.append(certain + avoided)
    return dict(
        trials=trials,
        seed=seed,
        common_bps=common_bps,
        selected=sorted(selected),
        baseline=tail(base),
        residual=tail(protected),
        fixed_net=certain,
        mean_net=round(mean(gain)),
        loss_trials=sum(x < 0 for x in gain),
    )
