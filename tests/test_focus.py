"""Exercise the offline conversion and the consumer's actual wire contract."""

import json
import subprocess
import sys
from decimal import localcontext
from pathlib import Path

import pytest

from aegis.focus import convert, write_new
from aegis.worker import decode

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "focus"
AWS, AZURE, USAGE = (DEMO / name for name in ("aws.csv", "azure.csv", "usage.csv"))


def modified(tmp_path, path, old, new):
    text = path.read_text()
    assert old in text
    dest = tmp_path / path.name
    dest.write_text(text.replace(old, new, 1))
    return dest


def test_exact_credit_net_and_largest_remainder_under_low_precision():
    with localcontext() as ctx:
        ctx.prec = 3
        events = convert([AWS, AZURE], USAGE)
    # AWS nets to 900.5 cents, split 3:1. Azure's two half cents make one
    # whole cent, assigned to the earlier hour on a tie.
    assert [e["cost_cents"] for e in events] == [676, 225, 501, 700]
    assert [e["revenue_cents"] for e in events] == [4200, 1800, 2500, 3500]
    assert [e["units"] for e in events] == [3, 1, 5, 7]
    assert len({e["event_id"] for e in events}) == 4


def test_credit_can_fully_offset_usage_and_preserve_meter(tmp_path):
    aws = modified(tmp_path, AWS, "-0.994999999999", "-9.999999999999")
    events = convert([aws, AZURE], USAGE)
    assert [(e["cost_cents"], e["units"]) for e in events[:2]] == [(0, 3), (0, 1)]


def test_reordered_inputs_are_byte_identical(tmp_path):
    reversed_paths = []
    for path in (AZURE, AWS, USAGE):
        header, *rows = path.read_text().splitlines()
        changed = tmp_path / path.name
        changed.write_text("\n".join([header, *reversed(rows)]), encoding="utf-8-sig")
        reversed_paths.append(changed)
    a, b = tmp_path / "a", tmp_path / "b"
    write_new(a, convert([AWS, AZURE], USAGE))
    write_new(b, convert(reversed_paths[:2], reversed_paths[2]))
    assert a.read_bytes() == b.read_bytes()


@pytest.mark.parametrize(
    "old,new,reason",
    [
        ("USD", "EUR", "only USD"),
        ("Credit,,", "Credit,Correction,", "correction"),
        ("Usage,,", "Tax,,", "category"),
        ("-0.994999999999", "0.01", "invalid sign"),
        ("-0.994999999999", "-10", "negative net"),
        ("9.999999999999", "NaN", "invalid decimal"),
        ("9.999999999999", "1e3", "invalid decimal"),
        ("9.999999999999", "0.1234567890123", "invalid decimal"),
        ("12:00:00Z", "12:30:00Z", "UTC hour"),
        ("12:00:00Z", "12:00:00+01:00", "UTC hour"),
        ("14:00:00Z", "12:00:00Z", "same-day"),
        ("2026-12-18T14", "2026-12-19T14", "same-day"),
        ("ProviderName", "SubAccountId", "expected exactly"),
        ("USD,", "USD,extra,", "column count"),
    ],
)
def test_refuses_unsupported_billing(tmp_path, old, new, reason):
    aws = modified(tmp_path, AWS, old, new)
    with pytest.raises(ValueError, match=reason):
        convert([aws, AZURE], USAGE)


@pytest.mark.parametrize(
    "old,new,reason",
    [
        ("W01", "W02", "mismatch"),
        ("lab-compute", "another", "ambiguous"),
        ("13:00:00Z", "12:00:00Z", "duplicate business"),
        ("13:00:00Z", "15:00:00Z", "missing business"),
        ("W01,3,", "W01,0,", "Units"),
        ("4200", "1.25", "RevenueCents"),
        ("4200", str(2**63), "RevenueCents"),
    ],
)
def test_requires_exact_meter_join(tmp_path, old, new, reason):
    usage = modified(tmp_path, USAGE, old, new)
    with pytest.raises(ValueError, match=reason):
        convert([AWS, AZURE], usage)


def test_rejects_replays_overlap_and_unmatched_usage(tmp_path):
    with pytest.raises(ValueError, match="duplicate Usage"):
        convert([AWS, AWS, AZURE], USAGE)
    with pytest.raises(ValueError, match="unmatched"):
        convert([AWS], USAGE)
    overlap = modified(tmp_path, AZURE, "13:00:00Z", "14:00:00Z")
    with pytest.raises(ValueError, match="overlapping"):
        convert([AWS, overlap], USAGE)


def test_failure_during_sync_leaves_no_partial_output(tmp_path, monkeypatch):
    def disk_full(_fd):
        raise OSError("disk full")

    monkeypatch.setattr("aegis.focus.os.fsync", disk_full)
    with pytest.raises(OSError, match="disk full"):
        write_new(tmp_path / "charges.ndjson", convert([AWS, AZURE], USAGE))
    assert list(tmp_path.iterdir()) == []


def test_cli_without_site_packages_and_worker_compatibility(tmp_path):
    out = tmp_path / "charges.ndjson"
    command = [
        sys.executable,
        "-B",
        "-S",
        "-m",
        "aegis.focus",
        "--usage",
        USAGE,
        "--out",
        out,
        AWS,
        AZURE,
    ]
    bad = subprocess.run([*command, AWS], cwd=ROOT, capture_output=True)
    assert bad.returncode == 2 and not out.exists()
    result = subprocess.run(command, cwd=ROOT, capture_output=True, check=True)
    assert json.loads(result.stdout) == {
        "events": 4,
        "cost_cents": 2102,
        "units": 16,
        "revenue_cents": 12000,
    }
    original = out.read_bytes()
    assert [decode(raw) for raw in original.splitlines()] == convert([AWS, AZURE], USAGE)
    replay = subprocess.run(command, cwd=ROOT, capture_output=True)
    assert replay.returncode == 2
    assert out.read_bytes() == original
    assert list(tmp_path.iterdir()) == [out]
