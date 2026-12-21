"""Catch stale public examples even when the two generated artifacts agree."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web" / "public"
README = (ROOT / "README.md").read_text()
NOTES = (ROOT / "docs" / "decisions.md").read_text()


def dollars(cents, places=2):
    return f"${cents / 100:,.{places}f}"


def test_document_links_and_demo_cases():
    pages = [ROOT / "README.md", ROOT / "warehouse/README.md", *(ROOT / "docs").glob("*.md")]
    cases = {c["id"] for c in json.loads((DATA / "snapshot.json").read_text())["cases"]}
    for page in pages:
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text()):
            if "#case/" in link:
                assert link.split("#case/")[-1] in cases, (page, link)
            if not link.startswith(("https://", "http://", "#")):
                target = (page.parent / link.split("#")[0]).resolve()
                assert target.is_relative_to(ROOT) and target.exists(), (page, link)


def test_public_value_bridge():
    report = json.loads((DATA / "decision-report.json").read_text())
    goals = report["totals"]
    for cents in [
        *map(goals.get, ("savings", "cost", "downside", "avoided", "net")),
        report["cash_net"],
    ]:
        assert dollars(cents) in README
    paths = report["sensitivity"]
    assert paths["extra_funding"]["plan"]["selected"] == report["plan"]["selected"]
    gain = paths["one_more_day"]["plan"]["value"] - goals["net"]
    assert dollars(gain) in README and dollars(gain) in NOTES
    for alternate in paths.values():
        assert dollars(alternate["plan"]["value"]) in NOTES


def test_public_selection_and_tail_tables():
    snapshot = json.loads((DATA / "snapshot.json").read_text())
    report = json.loads((DATA / "decision-report.json").read_text())
    catalog = {a["id"]: a for case in snapshot["cases"] for a in case["actions"]}
    for key in report["plan"]["selected"]:
        option = catalog[key]
        row = (
            f"| {key} · {option['title']} | {dollars(option['cost'], 0)} | "
            f"{option['effort']} | {dollars(option['net'])} |"
        )
        assert row in NOTES
    for run in report["simulation"]:
        row = [f"{run['common_bps'] / 100:g}%"]
        for metric, precision in [("p95", 0), ("worst_5pct_mean", 2)]:
            for side in ("baseline", "residual"):
                amount = run[side][metric]
                row.append(dollars(amount, precision if amount % 100 else 0))
        assert "| " + " | ".join(row) + " |" in NOTES


def test_distributed_project_licenses_match():
    license_text = (ROOT / "LICENSE").read_bytes()
    assert (ROOT / "collector/LICENSE").read_bytes() == license_text
    assert (DATA / "LICENSE.txt").read_bytes() == license_text
