"""Run against the Next.js export using Playwright's Chromium or CHROME_PATH."""

import json
import os
import threading
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

WEB = Path(__file__).resolve().parents[1]
OUT = WEB / "out"
PREFIX = "/aegis-cloud/"


class PagesHandler(SimpleHTTPRequestHandler):
    """Require the Pages subpath so broken asset URLs fail locally."""

    def do_GET(self):
        if not self.path.startswith(PREFIX):
            self.send_error(404)
            return
        self.path = self.path[len(PREFIX) - 1 :]
        super().do_GET()

    def log_request(self, code="-", size="-"):
        pass


@contextmanager
def serve():
    if not (OUT / "index.html").is_file():
        raise RuntimeError("Build web/out with npm run build before running browser tests.")
    handler = partial(PagesHandler, directory=OUT)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}{PREFIX}"
        finally:
            server.shutdown()
            thread.join()


def visit(page: Page, url: str, route: str, title: str):
    page.goto(url + "#" + route)
    expect(page.locator("h1")).to_have_text(title)


def download(page: Page, button: str) -> str:
    with page.expect_download() as event:
        page.get_by_role("button", name=button, exact=True).click()
    return event.value.path().read_text(encoding="utf-8")


def check_cases(page: Page, url: str, data: dict):
    find = page.locator
    rows = find(".case-list tbody tr")
    expect(find("h1")).to_have_text("Portfolio overview")
    find(".scope button").nth(1).click()
    expect(find(".case-list .cloud-mark").first).to_have_text("AWS")
    find(".scope button").last.click()
    expect(find(".case-list .cloud-mark").first).to_have_text("Azure")
    find(".scope button").first.click()
    find(".chart-control").press("End")
    expect(find(".chart-tip")).to_contain_text("Forecast")
    for metric in ("Demand", "Margin", "Spend"):
        page.get_by_role("button", name=metric, exact=True).click()
        find(".chart-control").press("Home")
        expect(find(".chart-tip")).to_contain_text("Actual")
    find(".trend select").select_option("120")
    find('a[href="#cases"]').last.click()
    expect(rows).to_have_count(len(data["cases"]))
    find('input[type="search"]').fill("AE-101")
    expect(rows).to_have_count(1)
    find(".downloads > button").click()
    assert json.loads(download(page, "Filtered JSON"))[0]["id"] == "AE-101"
    find('input[type="search"]').fill("")
    find('select[aria-label="Severity"]').select_option("Critical")
    expect(rows).to_have_count(sum(c["severity"] == "Critical" for c in data["cases"]))
    find('select[aria-label="Severity"]').select_option("")
    find(".downloads > button").click()
    assert len(download(page, "Filtered CSV").splitlines()) == len(data["cases"]) + 1
    for case in data["cases"]:
        find(f'.case-list a[href="#case/{case["id"]}"]').click()
        expect(find("h1")).to_have_text(case["name"])
        expect(find(".timeline li")).to_have_count(len(case["evidence"]))
        expect(find(".option")).to_have_count(len(case["actions"]))
        expect(find(".option .propose")).to_have_count(
            sum(not a["blocked"] for a in case["actions"])
        )
        expect(find(".chart svg path[d*=NaN]")).to_have_count(0)
        find(".crumb a").click()
        expect(rows).to_have_count(len(data["cases"]))
    print("Cloud filters, charts, CSV/JSON and every workload passed")


def check_plan(page: Page, url: str, report: dict):
    visit(page, url, "plan", "Action planner")
    find = page.locator

    def match(plan):
        expect(find('[data-testid="plan-value"]')).to_have_attribute(
            "data-cents", str(plan["value"])
        )
        selected = find("[data-selected]").evaluate_all(
            "rows => rows.map(row => row.dataset.selected)"
        )
        assert selected == plan["selected"], selected

    match(report["plan"])
    for name, scenario in report["sensitivity"].items():
        find("#restore").click()
        for control, value in scenario["assumptions"].items():
            find("#" + control).fill(str(value // 100 if control == "budget" else value))
        match(scenario["plan"])
        print("Matched Python optimizer", name)
    find("#capacity").fill("0")
    expect(find("[data-selected]")).to_have_count(0)
    find("#restore").click()
    match(report["plan"])
    find(".downloads > button").click()
    exported = json.loads(download(page, "Plan JSON"))
    assert exported["value"] == report["plan"]["value"]
    assert exported["selected"] == report["plan"]["selected"]


def check_reviews(page: Page, url: str):
    find = page.locator
    # Two independent options on one case. The winner must invalidate its sibling.
    for suffix in ("B", "A"):
        visit(page, url, "case/AE-101", "Atlas Inference")
        find(f'[data-action="AE-101-{suffix}"]').click()
        expect(find("h1")).to_have_text("Approval desk")
    current = find('[data-proposal="P-002"]')
    current.get_by_role("button", name="Approve as security").click()
    expect(current.locator(".badge")).to_have_text("pending")
    current.get_by_role("button", name="Switch to finance").click()
    current.get_by_role("button", name="Approve as finance").click()
    expect(current.locator(".badge")).to_have_text("applied")
    expect(find('[data-proposal="P-001"] .badge')).to_have_text("stale")
    visit(page, url, "case/AE-101", "Atlas Inference")
    expect(find(".propose")).to_have_count(0)
    for event, label in (("rejected", "Reject"), ("expired", "+24 hours")):
        visit(page, url, "case/AE-103", "Harbor Archive")
        find('[data-action="AE-103-A"]').click()
        page.get_by_role("button", name=label).click()
        expect(find(".proposal .badge").first).to_have_text(event)
    audit = json.loads(download(page, "Audit JSON"))
    assert audit["simulation"] is True
    assert {e["actor"] for e in audit["audit"]} == {"security", "finance", "analyst", "system"}
    assert [p["status"] for p in audit["proposals"]] == ["expired", "rejected", "applied", "stale"]
    print("Role separation, competing proposals, rejection, expiry and audit passed")


def check_outputs(page: Page, url: str, report: dict):
    visit(page, url, "quality", "Data & models")
    for button, metric in (("95th percentile", "p95"), ("Worst 5% mean", "worst_5pct_mean")):
        page.get_by_role("button", name=button).click()
        for i, simulation in enumerate(report["simulation"]):
            row = page.locator(".comparison").nth(i)
            for j, key in enumerate(("baseline", "residual")):
                expect(row.locator(".loss").nth(j)).to_have_attribute(
                    "data-cents", str(simulation[key][metric])
                )
    visit(page, url, "report", "Executive report")
    page.emulate_media(media="print")
    expect(page.locator(".sidebar")).to_be_hidden()
    assert page.pdf(format="A4").startswith(b"%PDF")
    page.emulate_media(media="screen")
    print("Loss comparisons and print export passed")


def check_layout(page: Page, url: str):
    for width in (1440, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 880})
        for route, title in (
            ("overview", "Portfolio overview"),
            ("cases", "Case explorer"),
            ("case/AE-101", "Atlas Inference"),
            ("plan", "Action planner"),
            ("reviews", "Approval desk"),
            ("quality", "Data & models"),
            ("report", "Executive report"),
        ):
            visit(page, url, route, title)
            assert page.evaluate("document.body.scrollWidth <= innerWidth"), (width, route)
    page.get_by_role("button", name="Menu").click()
    page.locator('nav a[href="#overview"]').click()
    expect(page.locator("h1")).to_have_text("Portfolio overview")
    expect(page.locator(".sidebar")).to_be_hidden()
    print("Desktop, tablet, mobile and navigation passed")


def main():
    data = json.loads((OUT / "snapshot.json").read_text(encoding="utf-8"))
    report = json.loads((OUT / "decision-report.json").read_text(encoding="utf-8"))
    with (
        serve() as url,
        sync_playwright() as playwright,
        playwright.chromium.launch(executable_path=os.getenv("CHROME_PATH")) as browser,
    ):
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
        page.on(
            "request",
            lambda r: (
                errors.append(r.url) if not r.url.startswith((url, "blob:", "data:")) else None
            ),
        )
        page.goto(url)
        check_cases(page, url, data)
        check_plan(page, url, report)
        check_reviews(page, url)
        check_outputs(page, url, report)
        check_layout(page, url)
        assert not errors, errors


if __name__ == "__main__":
    main()
