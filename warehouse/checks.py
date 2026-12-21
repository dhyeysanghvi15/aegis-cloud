"""Fault checks use only the run's randomly named scratch database."""

import json
import sys


def require(condition, evidence):
    if not condition:
        raise AssertionError(evidence)


def exercise(db, charges, ledger):
    def control_test(records):
        db.execute("TRUNCATE TABLE controls")
        db.insert("controls", records)
        return db.audit()

    # Shift a penny inside the same month. Monthly and margin totals still match.
    ledger[0]["cost_cents"] += 1
    ledger[1]["cost_cents"] -= 1
    audit = control_test(ledger)
    require(audit["daily_mismatches"] == 2 and audit["invoice_failures"] == 0, audit)

    ledger[1]["cost_cents"] += 1
    audit = control_test(ledger)
    require(audit["daily_mismatches"] == 1 and audit["invoice_failures"] == 1, audit)

    ledger[0]["cost_cents"] -= 1
    ledger[-1]["rate_effect"] += 1
    audit = control_test(ledger)
    require(audit["margin_failures"] == 1 and audit["daily_mismatches"] == 0, audit)

    ledger[-1]["rate_effect"] -= 1
    control_test(ledger)
    first, second, tail = charges.split(b"\n", 2)
    event = json.loads(first)
    db.insert("landing", [{**event, "cost_cents": event["cost_cents"] + 1}])
    audit = db.audit()
    require(audit["conflicting_payloads"] == 1, audit)

    # Replacing an hour with a retry leaves the raw volume unchanged.
    db.execute("TRUNCATE TABLE landing")
    db.execute("INSERT INTO landing FORMAT JSONEachRow", b"\n".join([second, second, tail]))
    audit = db.audit()
    require(audit["received"] == charges.count(b"\n"), audit)
    require(audit["daily_mismatches"] == 1 and audit["conflicting_payloads"] == 0, audit)

    # All weights tie. Two cents remain after flooring, so accounts A and B win.
    # Reverse the insert order to verify a stable tie break.
    for names in ("CBA", "ABC"):
        db.execute("TRUNCATE TABLE landing")
        db.insert(
            "landing",
            [
                {
                    **event,
                    "workload": key,
                    "account": key,
                    "units": 1,
                    "event_id": f"{key}:{event['day']}:{event['hour']:02d}",
                    "cost_cents": 40 if key == "C" else 0,
                }
                for key in names
            ],
        )
        rows = db.rows("SELECT allocated_cents, showback_cents FROM allocations ORDER BY account")
        require([r["allocated_cents"] for r in rows] == [1, 1, 0], rows)
        require([r["showback_cents"] for r in rows] == [1, 1, 38], rows)
    print(
        "Passed daily offsets, invoice drift, margin drift, event conflict, missing hour and rounding ties.",
        file=sys.stderr,
    )
