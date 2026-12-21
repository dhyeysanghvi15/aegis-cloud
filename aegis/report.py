"""Generate the reproducible decision appendix consumed by reviewers."""

import argparse
import json
from pathlib import Path

from .planner import optimize
from .stress import evaluate


def summarize(snapshot):
    cases = snapshot["cases"]
    by_id = {a["id"]: a for c in cases for a in c["actions"]}
    plan = optimize(cases)
    selection = [by_id[k] for k in plan["selected"]]
    totals = {
        field: sum(a[field] for a in selection)
        for field in ("savings", "avoided", "cost", "downside", "net", "effort")
    }
    # Scenario effects are measured against the same counterfactual. The fourth
    # run tests the hard case where the risk estimates have no monetary value.
    alternatives = {
        "budget_cut": {"budget": 3_000_000},
        "one_more_day": {"capacity": plan["capacity"] + 1},
        "extra_funding": {"budget": plan["budget"] + 1_000_000},
        "cash_only": {"risk": 0},
        "stress": {"savings": 60, "risk": 50, "downside": 200},
    }
    tests = {
        name: dict(assumptions=opts, plan=optimize(cases, **opts))
        for name, opts in alternatives.items()
    }
    for test in tests.values():
        test["added"] = sorted(set(test["plan"]["selected"]) - set(plan["selected"]))
        test["removed"] = sorted(set(plan["selected"]) - set(test["plan"]["selected"]))
    return {
        "basis": "Synthetic 30-day USD cents, capacity in engineer-days",
        "as_of": snapshot["as_of"],
        "plan": plan,
        "totals": totals,
        "cash_net": totals["savings"] - totals["cost"] - totals["downside"],
        "sensitivity": tests,
        "simulation": [
            evaluate(snapshot, plan["selected"], common_bps=common) for common in [0, 3000, 10000]
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=Path("web/public/snapshot.json"))
    args = parser.parse_args()
    print(
        json.dumps(
            summarize(json.loads(args.snapshot.read_text(encoding="utf-8"))),
            indent=2,
            sort_keys=True,
        )
    )
