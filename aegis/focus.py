"""Allocate a normalized FOCUS 1.0 CSV subset to Aegis hourly NDJSON, offline."""

import argparse
import csv
import json
import os
import re
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from .charges import END, START, identity

DIMENSIONS = ("ProviderName", "SubAccountId", "RegionId", "ServiceName")
BILLING = DIMENSIONS + (
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ChargeCategory",
    "ChargeClass",
    "BillingCurrency",
    "BilledCost",
)
BUSINESS = DIMENSIONS + ("HourStart", "Workload", "Units", "RevenueCents")
PROFILES = {p["workload"]: p for p in map(identity, range(12))}
HOUR = timedelta(hours=1)


def _read(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        header = next(reader, [])
        if sorted(header) != sorted(fields):
            raise ValueError(f"{path}: expected exactly {','.join(fields)}")
        for values in reader:
            where = f"{path}:{reader.line_num}"
            if len(values) != len(header):
                raise ValueError(f"{where}: wrong column count")
            row = dict(zip(header, values, strict=True))
            for field, value in row.items():
                if (
                    value != value.strip()
                    or not value.isprintable()
                    or (not value and field != "ChargeClass")
                ):
                    raise ValueError(f"{where}: invalid {field}")
            if row["ProviderName"] not in ("AWS", "Azure"):
                raise ValueError(f"{where}: unsupported provider")
            yield where, tuple(row[f] for f in DIMENSIONS), row
        if reader.line_num < 2:
            raise ValueError(f"{path}: empty CSV")


def _hour(raw, where):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:00:00Z", raw):
        raise ValueError(f"{where}: expected UTC hour YYYY-MM-DDTHH:00:00Z")
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"{where}: invalid UTC hour") from exc


def _meter(path):
    hours, sources, workloads = {}, {}, {}
    for where, source, row in _read(path, BUSINESS):
        hour = _hour(row["HourStart"], where)
        profile = PROFILES.get(row["Workload"])
        if not profile or profile["cloud"] != source[0] or profile["region"] != source[2]:
            raise ValueError(f"{where}: workload, provider or region mismatch")
        workload = profile["workload"]
        if (
            sources.setdefault(source, workload) != workload
            or workloads.setdefault(workload, source) != source
        ):
            raise ValueError(f"{where}: ambiguous workload mapping")
        if (source, hour) in hours:
            raise ValueError(f"{where}: duplicate business hour")
        for field in ("Units", "RevenueCents"):
            value = row[field]
            minimum = 1 if field == "Units" else 0
            if not re.fullmatch(r"[0-9]{1,19}", value) or not minimum <= int(value) < 2**63:
                raise ValueError(f"{where}: invalid {field}")
        hours[source, hour] = {
            "event_id": f"{workload}:{hour.date()}:{hour.hour:02}",
            **{k: profile[k] for k in ("workload", "cloud", "account", "region", "service")},
            "day": hour.date().isoformat(),
            "hour": hour.hour,
            "units": int(row["Units"]),
            "revenue_cents": int(row["RevenueCents"]),
        }
    return hours


def _periods(paths):
    periods = defaultdict(dict)
    for path in paths:
        for where, source, row in _read(path, BILLING):
            if row["BillingCurrency"] != "USD":
                raise ValueError(f"{where}: only USD is supported")
            start = _hour(row["ChargePeriodStart"], where)
            end = _hour(row["ChargePeriodEnd"], where)
            if (
                not START <= start.date() <= END
                or end <= start
                or (end - HOUR).date() != start.date()
            ):
                raise ValueError(f"{where}: expected one positive same-day lab period")
            category = row["ChargeCategory"]
            if row["ChargeClass"] or category not in ("Usage", "Credit"):
                raise ValueError(f"{where}: unsupported charge category or correction")
            raw = row["BilledCost"]
            if not re.fullmatch(r"-?[0-9]{1,16}(\.[0-9]{1,12})?", raw):
                raise ValueError(f"{where}: invalid decimal BilledCost")
            # Decimal parses the text exactly. Fraction preserves every digit
            # through division, even for repeating unit shares such as 1/3.
            cents = Fraction(Decimal(raw)) * 100
            if (category == "Credit") != (cents < 0):
                raise ValueError(f"{where}: invalid sign for {category}")
            entry = periods[source, start, end]
            if category in entry:
                raise ValueError(f"{where}: duplicate {category} for the same period")
            entry[category] = cents
    return periods


def _allocate(shares):
    """Round a source-day once and distribute spare cents by largest remainder."""
    total = sum(value for _, value in shares)
    target = int(total + Fraction(1, 2))
    for event, value in shares:
        event["cost_cents"] = int(value)
    spare = target - sum(event["cost_cents"] for event, _ in shares)
    ranked = sorted(shares, key=lambda pair: (-(pair[1] % 1), pair[0]["event_id"]))
    for event, _ in ranked[:spare]:
        event["cost_cents"] += 1


def convert(paths: list[Path], usage: Path) -> list[dict]:
    """Require a one-to-one match of every source hour before returning any rows."""
    hours = _meter(usage)
    daily = defaultdict(list)
    for (source, start, end), entry in _periods(paths).items():
        net = sum(entry.values())
        if "Usage" not in entry or net < 0:
            raise ValueError(f"{start}: orphan credit or negative net cost")
        batch = []
        for i in range((end - start) // HOUR):
            slot = start + i * HOUR
            event = hours.pop((source, slot), None)
            if event is None:
                raise ValueError(f"{slot}: missing business hour or overlapping billing periods")
            batch.append(event)
        units = sum(event["units"] for event in batch)
        for event in batch:
            daily[source, start.date()].append((event, net * event["units"] / units))
    if hours:
        raise ValueError(f"{len(hours)} unmatched business hours")
    events = []
    for shares in daily.values():
        _allocate(shares)
        events.extend(event for event, _ in shares)
    return sorted(events, key=lambda event: event["event_id"])


def write_new(output: Path, events: list[dict]):
    """Publish a complete, synced file without replacing an existing destination."""
    staging = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=output.parent, delete=False
    )
    try:
        with staging:
            for event in events:
                staging.write(json.dumps(event, separators=(",", ":")) + "\n")
            staging.flush()
            os.fsync(staging.fileno())
        os.link(staging.name, output)
    finally:
        os.unlink(staging.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("billing", type=Path, nargs="+", help="normalized billing CSVs")
    parser.add_argument("--usage", type=Path, required=True, help="hourly business CSV")
    parser.add_argument("--out", type=Path, required=True, help="new NDJSON file")
    args = parser.parse_args()
    try:
        events = convert(args.billing, args.usage)
        write_new(args.out, events)
    except (OSError, csv.Error, ValueError) as exc:
        parser.error(str(exc))
    totals = {k: sum(e[k] for e in events) for k in ("cost_cents", "revenue_cents", "units")}
    print(json.dumps({"events": len(events), **totals}))


if __name__ == "__main__":
    main()
