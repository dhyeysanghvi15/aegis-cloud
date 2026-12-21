"""Run the ClickHouse reconciliation against generated charges and a frozen snapshot."""

import argparse
import json
import os
import secrets
from contextlib import closing, contextmanager
from datetime import date, timedelta
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

SQL = Path(__file__).with_name("sql")
AUDIT = (SQL / "audit.sql").read_text()
METRICS = ("cost_cents", "revenue_cents", "units")


class ClickHouse:
    def __init__(self):
        self.database = "default"
        self.port = int(os.getenv("CH_PORT", "8123"))
        self.auth = {
            "X-ClickHouse-User": os.getenv("CH_USER", "default"),
            "X-ClickHouse-Key": os.getenv("CH_PASSWORD", ""),
        }

    def execute(self, statement, data=b""):
        options = urlencode(
            {
                "database": self.database,
                "output_format_json_quote_64bit_integers": 0,
                "wait_end_of_query": 1,
                "max_threads": 4,
            }
        )
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=30)) as conn:
            conn.request("POST", "/?" + options, statement.encode() + b"\n" + data, self.auth)
            response = conn.getresponse()
            body = response.read()
            if response.status != 200:
                raise RuntimeError(f"ClickHouse HTTP {response.status}: {body[:1200].decode()}")
            return body

    def rows(self, statement):
        data = self.execute(statement + "\nFORMAT JSONEachRow")
        return [json.loads(line) for line in data.splitlines()]

    def audit(self):
        return self.rows(AUDIT)[0]

    def insert(self, table, rows):
        data = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        self.execute(f"INSERT INTO {table} FORMAT JSONEachRow", data)

    @contextmanager
    def isolated(self):
        name = "aegis_" + secrets.token_hex(10)
        self.execute(f"CREATE DATABASE {name}")
        self.database = name
        try:
            for model in sorted(SQL.glob("[0-9]*.sql")):
                self.execute(model.read_text())
            yield self
        finally:
            self.database = "default"
            self.execute(f"DROP DATABASE {name} SYNC")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def controls(snapshot):
    """Import the daily control ledger. Window effects appear once, on the last day."""
    require(snapshot["currency"] == "USD" and snapshot["schema"] == 1, "Wrong snapshot schema")
    end = date.fromisoformat(snapshot["as_of"])
    days = [(end - timedelta(days=i)).isoformat() for i in reversed(range(120))]
    cases = snapshot["cases"]
    require(len(cases) == len({c["workload"] for c in cases}) == 12, "Expected 12 workloads")
    for case in cases:
        history = case["history"]
        require([d["day"] for d in history] == days, f"Noncontiguous history: {case['workload']}")
        info = {k: case[k] for k in ("workload", "cloud", "account", "region", "service")}
        model = case["analysis"]
        for day, baseline in zip(history, model["baseline"], strict=True):
            final = day["day"] == days[-1]
            values = {
                **{k: day[k] for k in METRICS},
                "baseline_cents": baseline,
                "volume_effect": model["volume_effect"] if final else 0,
                "rate_effect": model["rate_effect"] if final else 0,
            }
            require(all(type(n) is int for n in values.values()), "Non-integer ledger field")
            yield {**info, "day": day["day"], **values}


def verify(db, charges, snapshot):
    ledger = list(controls(snapshot))
    db.execute("INSERT INTO landing FORMAT JSONEachRow", charges)
    db.insert("controls", ledger)
    audit = db.audit()
    for field in (
        "conflicting_payloads",
        "daily_mismatches",
        "invalid_allocations",
        "invoice_failures",
        "margin_failures",
    ):
        require(audit[field] == 0, f"{field} failed for {audit[field]} groups")
    expected = snapshot["quality"]
    for field in ("received", "rejected", "duplicates", "unique_events"):
        target = expected["unique" if field == "unique_events" else field]
        require(audit[field] == target, f"Expected {field}={target}, saw {audit[field]}")

    invoices = db.rows("SELECT * FROM invoices ORDER BY month, cloud")
    allocations = db.rows("SELECT * FROM allocations ORDER BY month, cloud, account")
    bridge = db.rows("SELECT * FROM margin_bridge ORDER BY cloud, account")
    require(len(bridge) == len({(r["cloud"], r["account"]) for r in ledger}), "Missing account")
    summary = {
        "clickhouse": db.rows("SELECT version() AS engine")[0]["engine"],
        "as_of": snapshot["as_of"],
        "audit": audit,
        "workload_days": len(ledger),
        "invoices": len(invoices),
        "allocations": len(allocations),
        "tenants": len(bridge),
        "billed_cents": sum(row["invoice_cents"] for row in invoices),
        "shared_pool_cents": sum(row["pool_cents"] for row in invoices),
        "showback_cents": sum(row["showback_cents"] for row in allocations),
        "margin_by_cloud": {
            cloud: {
                k: sum(r[k] for r in bridge if r["cloud"] == cloud)
                for k in bridge[0]
                if k.endswith("_cents")
            }
            for cloud in sorted({r["cloud"] for r in bridge})
        },
    }
    return {"summary": summary, "invoices": invoices, "allocations": allocations, "bridge": bridge}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--snapshot", type=Path, default=Path("web/public/snapshot.json"))
    parser.add_argument(
        "--out", type=Path, help="Save all invoices, allocations and margin bridges"
    )
    parser.add_argument("--test", action="store_true", help="Also run controlled fault cases")
    args = parser.parse_args()
    charges = args.input.read_bytes()
    snapshot = json.loads(args.snapshot.read_text())
    with ClickHouse().isolated() as db:
        report = verify(db, charges, snapshot)
        if args.test:
            from checks import exercise

            exercise(db, charges, list(controls(snapshot)))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report["summary"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
