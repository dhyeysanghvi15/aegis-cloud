"""Check both model invariants and an independent mixed-integer reference solve."""

import json
from copy import deepcopy
from pathlib import Path
from random import Random

import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy.optimize import Bounds, LinearConstraint, milp

from aegis.api import serve
from aegis.charges import charges, deliveries
from aegis.planner import optimize
from aegis.report import summarize
from aegis.snapshot import build, classify, reconcile
from aegis.stress import evaluate, tail

DATA = Path(__file__).resolve().parents[1] / "web" / "public"


@pytest.fixture(scope="module")
def snapshot():
    return json.loads((DATA / "snapshot.json").read_text())


def test_publication(snapshot):
    assert build() == snapshot
    assert build(reversed(list(charges()))) == snapshot
    assert len(list(deliveries())) == 35244
    assert snapshot["quality"] == {
        "unique": 34560,
        "received": 35244,
        "duplicates": 540,
        "rejected": 144,
    }
    assert len(snapshot["cases"]) == 12
    assert sum(d["cost_cents"] for c in snapshot["cases"] for d in c["history"]) == 276659235
    for case in snapshot["cases"]:
        series = case["history"]
        data = case["analysis"]
        assert (
            sum(x["cost_cents"] for x in series[-14:]) - sum(data["baseline"][-14:])
            == data["rate_effect"] + data["volume_effect"]
        )
        assert len({h["day"] for h in series}) == 120
        assert len(data["forecast"]) == 30
        assert all(0 <= d["low"] <= d["expected"] <= d["high"] for d in data["forecast"])
        for action in case["actions"]:
            assert action["approvals"] and set(action["approvals"]) <= {"finance", "security"}
            assert action["avoided"] <= case["exposure"]
            assert (
                action["net"]
                == action["savings"] + action["avoided"] - action["cost"] - action["downside"]
            )


@pytest.mark.parametrize("fault", ["missing", "repeated", "offsetting", "attribute", "unknown"])
def test_corrupt_ledger_never_publishes(fault):
    rows = list(charges())
    if fault == "missing":
        rows.pop()
    if fault == "repeated":
        rows[-1] = rows[0].copy()
    if fault == "offsetting":
        rows[0]["cost_cents"] += 1
        rows[1]["cost_cents"] -= 1
    if fault == "attribute":
        rows[-1]["cloud"] = "AWS"
    if fault == "unknown":
        rows[-1]["event_id"] = "new"
    with pytest.raises(ValueError):
        reconcile(rows)


def test_evidence_can_reverse_a_cost_only_decision(snapshot):
    _, checkout, archive, *_ = snapshot["cases"]
    assert checkout["analysis"]["anomaly_score"] > archive["analysis"]["anomaly_score"]
    assert checkout["verdict"] == "Monitor"
    assert archive["verdict"] == "Contain"
    assert classify({"Evidence missing"}, checkout["analysis"], 0)[0] == "Investigate"
    assert (
        classify(
            {
                "Approved launch",
                "Paid growth",
                "Healthy service",
                "Privilege change",
                "External access",
            },
            checkout["analysis"],
            0,
        )[0]
        == "Contain"
    )


def reference(cases, budget, capacity):
    # Independent binary MILP, one variable per eligible option. This solver
    # receives neither the dynamic-program states nor its selected actions.
    rows = [(c["id"], a) for c in cases for a in c["actions"] if not a["blocked"]]
    objective = np.array([-a["net"] for _, a in rows])
    matrix = [[a[key] for _, a in rows] for key in ["cost", "effort"]]
    matrix.extend([[int(cid == c["id"]) for cid, _ in rows] for c in cases])
    constraints = LinearConstraint(matrix, lb=0, ub=[budget, capacity] + [1] * len(cases))
    result = milp(
        c=objective,
        integrality=np.ones(len(rows)),
        bounds=Bounds(0, 1),
        constraints=constraints,
        options={"mip_rel_gap": 0.0},
    )
    assert result.success, result.message
    return round(-result.fun)


def test_optimizer_against_highs(snapshot):
    cases = snapshot["cases"]
    rng = Random(453)
    inputs = [(0, 0), (6000000, 20), (99999999, 100), (4000000, 2)]
    inputs.extend((rng.randrange(10_000_000), rng.randrange(40)) for _ in range(28))
    for budget, capacity in inputs:
        plan = optimize(cases, budget, capacity)
        assert plan["value"] == reference(cases, budget, capacity)
        selected = [a for c in cases for a in c["actions"] if a["id"] in plan["selected"]]
        assert all(not a["blocked"] for a in selected)
        assert len(set(a["id"][:-2] for a in selected)) == len(selected)
        assert sum(a["cost"] for a in selected) <= budget
        assert sum(a["effort"] for a in selected) <= capacity
        assert sum(a["net"] for a in selected) == plan["value"]


def test_ties_and_monotonicity(snapshot):
    original = snapshot["cases"]
    assert optimize(list(reversed(original))) == snapshot["plan"]
    tied = deepcopy(original[0])
    action = tied["actions"][0]
    tied["actions"] = [dict(action, id="b"), dict(action, id="a")]
    assert optimize([tied])["selected"] == ["a"]
    tied["actions"][1]["effort"] += 1
    assert optimize([tied])["selected"] == ["b"]
    values = [optimize(original, capacity=k)["value"] for k in range(35)]
    assert values == sorted(values)
    with pytest.raises(ValueError):
        optimize(original, budget=-1)


def test_trial_pairing_and_report(snapshot):
    result = evaluate(snapshot, [], trials=300)
    assert result["baseline"] == result["residual"] and result["mean_net"] == 0
    summary = summarize(snapshot)
    assert summary == json.loads((DATA / "decision-report.json").read_text())
    assert summary == json.loads((DATA.parents[1] / "docs" / "decision-report.json").read_text())
    assert summary["totals"]["net"] == summary["plan"]["value"]
    assert tail(list(range(1, 101)))["p95"] == 95
    for run in summary["simulation"]:
        assert run["residual"]["worst_5pct_mean"] <= run["baseline"]["worst_5pct_mean"]


@pytest.mark.parametrize(
    "ids", [["AE-101-A", "AE-101-A"], ["AE-101-A", "AE-101-B"], ["AE-101-C"], ["unknown"]]
)
def test_ineligible_stress_action(snapshot, ids):
    with pytest.raises(ValueError):
        evaluate(snapshot, ids, trials=100)


def test_read_only_analysis_endpoints(snapshot):
    # No lifespan here. Planning is independent of the credentialed write path.
    client = TestClient(serve(snapshot))
    assert client.post("/v1/plan", json={}).json() == snapshot["plan"]
    assert client.post("/v1/plan", json={"savings": -1}).status_code == 422
    assert client.post("/v1/stress", json={"selected": ["AE-101-C"]}).status_code == 422
    assert client.post("/v1/stress", json={"selected": [], "trials": 50001}).status_code == 422
    assert (
        client.post("/v1/stress", json={"selected": ["AE-103-A"], "trials": 100}).status_code == 200
    )
    assert client.get("/api/missing-user-label").status_code == 404
    body = client.get("/metrics").text
    assert "aegis_http_requests_total" in body and "missing-user-label" not in body
    assert "aegis_exposure_usd" in body
