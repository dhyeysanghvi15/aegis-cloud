"""Behavior at the Kafka/PostgreSQL boundary. Each DB test gets a fresh schema."""

import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from aegis import worker
from aegis.charges import SIZE, charges, deliveries
from aegis.worker import TOPIC, Delivery, decode, persist, rows, verify

FIRST = next(charges())
KEY = FIRST["event_id"].encode()


def encode(row):
    return json.dumps(row, separators=(",", ":")).encode()


def message(offset=0, partition=0, **changes):
    return Delivery(partition, offset, KEY, encode({**FIRST, **changes}))


@pytest.fixture
def db(monkeypatch):
    if not os.getenv("DATABASE_URL"):
        pytest.skip("set DATABASE_URL to exercise an isolated PostgreSQL schema")
    schema = f"worker_{uuid4().hex}"
    name = sql.Identifier(schema)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(name))
        try:
            conn.execute(sql.SQL("SET search_path TO {}").format(name))
            monkeypatch.setenv(
                "DATABASE_URL",
                make_conninfo(os.environ["DATABASE_URL"], options=f"-csearch_path={schema}"),
            )
            worker.init(conn)
            yield conn
        finally:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(name))


@pytest.mark.parametrize(
    "changes",
    [
        {"hour": True},
        {"hour": 24},
        {"units": 0},
        {"revenue_cents": False},
        {"revenue_cents": 2**63},
        {"cost_cents": 1.0},
        {"cost_cents": -1},
        {"cost_cents": None},
        {"units": "10"},
        {"extra": 1},
        {"event_id": "wrong"},
        {"cloud": "Azure"},
        {"day": "2026-02-29"},
        {"day": "20260823"},
        {"day": "2025-12-01", "event_id": "W01:2025-12-01:00"},
        {"account": "aws-999"},
        {"workload": []},
        {"service": "GPU compute\x00"},
        {"region": "other"},
    ],
)
def test_strict_schema(changes):
    with pytest.raises(ValueError):
        decode(message(**changes).value)


@pytest.mark.parametrize(
    "raw",
    [
        None,
        b"",
        b"\xff",
        b"{",
        b"[]",
        b'{"a":1,"a":1}',
        b"[" * 2000,
        b"X" * 524289,
        b'{"hour":0,' + encode(FIRST)[1:],
    ],
)
def test_bad_json_is_classified(raw):
    with pytest.raises(ValueError):
        decode(raw)


def test_hard_limits():
    row = {**FIRST, "cost_cents": 0, "revenue_cents": 2**63 - 1, "units": 1}
    assert decode(encode(row)) == row


def test_replays_conflicts_and_quarantine(db):
    altered = message(2, units=FIRST["units"] + 1)
    malformed = Delivery(0, 3, None, b"\xff\x00")
    wrong_key = Delivery(0, 4, b"wrong", encode(FIRST))
    batch = [
        message(),
        message(1),
        altered,
        malformed,
        wrong_key,
        Delivery(0, 5, KEY, None),
        message(6, cost_cents=-1),
    ]
    assert persist(db, TOPIC, batch) == dict(accepted=1, duplicate=1, conflict=1, invalid=4)
    assert persist(db, TOPIC, batch) == {}
    assert rows(db) == [FIRST]
    assert db.execute(
        "SELECT kafka_offset, evidence FROM ledger_quarantine ORDER BY kafka_offset"
    ).fetchall() == [(m.offset, m.value) for m in batch[2:]]
    # Another partition can reuse offset zero but cannot overwrite the accepted charge.
    assert persist(db, TOPIC, [message(0, 1, cost_cents=1), message(1, 1)]) == dict(
        conflict=1, duplicate=1
    )
    assert rows(db) == [FIRST]
    with pytest.raises(RuntimeError, match="coordinate reused"):
        persist(db, TOPIC, [message(1, cost_cents=2)])
    assert db.execute("SELECT count(*) FROM ledger_receipts").fetchone() == (9,)


def test_pg_failure_rolls_back_charge_and_leaves_kafka_uncommitted(db):
    # Force an error after the charges INSERT and before the receipt COPY completes.
    db.execute("ALTER TABLE ledger_receipts ADD CHECK (kafka_offset <> 7)")
    ledger = worker.Ledger()
    ledger.conn = db
    consumer = Mock()
    with pytest.raises(psycopg.errors.CheckViolation):
        worker.process(consumer, ledger, [message(6), message(7)])
    consumer.commit.assert_not_called()
    assert rows(db) == []
    assert db.execute("SELECT count(*) FROM ledger_receipts").fetchone() == (0,)


def test_offset_failure_then_redelivery_does_not_double_count(db):
    ledger = worker.Ledger()
    ledger.conn = db
    consumer = Mock()
    consumer.commit.side_effect = RuntimeError("interrupted commit")
    batch = [message(4), message(5), message(9, 1)]
    with pytest.raises(RuntimeError, match="interrupted"):
        worker.process(consumer, ledger, batch)
    assert rows(db) == [FIRST]
    # Simulate restart after the database commit but before offset acknowledgement.
    resumed = Mock()
    resumed.commit.side_effect = lambda *, offsets, asynchronous: offsets
    worker.process(resumed, ledger, batch)
    kwargs = resumed.commit.call_args.kwargs
    assert kwargs["asynchronous"] is False
    assert {(p.partition, p.offset) for p in kwargs["offsets"]} == {(0, 6), (1, 10)}
    assert db.execute(
        "SELECT outcome,count(*) FROM ledger_receipts GROUP BY outcome ORDER BY 1"
    ).fetchall() == [("accepted", 1), ("duplicate", 2)]
    resumed.commit.side_effect = lambda *, offsets, asynchronous: offsets[:1]
    with pytest.raises(RuntimeError, match="partial"):
        worker.process(resumed, ledger, batch)


def test_database_retries_are_bounded(monkeypatch):
    connect = Mock(side_effect=psycopg.OperationalError())
    sleep = Mock()
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setattr(worker.time, "sleep", sleep)
    consumer = Mock()
    with pytest.raises(psycopg.OperationalError):
        worker.process(consumer, worker.Ledger(), [message()])
    consumer.commit.assert_not_called()
    assert connect.call_count == 5
    assert [call.args[0] for call in sleep.call_args_list] == [0.25, 0.5, 1, 2]


def test_full_corpus_replay_and_independent_reconciliation(db):
    reference = [encode(row) for row in deliveries()]
    assert len(reference) == 35244
    counts = Counter()
    for run in range(2):
        stream = (
            Delivery(0, n + len(reference) * run, json.loads(raw)["event_id"].encode(), raw)
            for n, raw in enumerate(reference)
        )
        for batch in batched(stream, 1000):
            counts.update(persist(db, TOPIC, batch))
        result = verify(db, TOPIC, reference, run + 1)
        assert result["unique"] == result["accepted"] == SIZE == 34560
        assert result["duplicate"] == counts["duplicate"] == 540 + run * 35244 - 144 * run
        assert result["invalid"] == counts["invalid"] == 144 * (run + 1)
        assert result["received"] == counts.total() == 35244 * (run + 1)
    # Equal totals cannot hide one changed value or a swapped receipt.
    db.execute("UPDATE charges SET units=units+1 WHERE event_id=%s", (FIRST["event_id"],))
    db.execute("UPDATE ledger_receipts SET payload_hash='bad' WHERE kafka_offset=0")
    db.execute(
        "UPDATE ledger_receipts SET evidence='lost' WHERE outcome='invalid' AND kafka_offset<300"
    )
    with pytest.raises(ValueError, match='"changed": 1') as err:
        verify(db, TOPIC, reference, 2)
    assert '"corrupt_receipts": 1' in str(err.value)
    assert '"missing_receipts": 1' in str(err.value)
    assert '"extra_receipts": 1' in str(err.value)
    with pytest.raises(ValueError, match="complete"):
        verify(db, TOPIC, reference[:100], 1)


def test_two_consumers_cannot_replace_a_charge(db):
    workers = [worker.Ledger(), worker.Ledger()]
    barrier = Barrier(2, timeout=10)

    def write(partition):
        barrier.wait()
        return workers[partition].write([message(0, partition, cost_cents=600 + partition)])

    try:
        for ledger in workers:
            ledger.write([])
        with ThreadPoolExecutor(max_workers=2) as pool:
            left, right = pool.map(write, [0, 1])
        assert left + right == dict(accepted=1, conflict=1)
        winner = 0 if left["accepted"] else 1
        assert rows(db) == [{**FIRST, "cost_cents": 600 + winner}]
        # An actual closed connection forces reconnection to the same schema.
        workers[winner].conn.close()
        assert workers[winner].write([message(0, winner, cost_cents=600 + winner)]) == {}
        assert db.execute("SELECT count(*) FROM ledger_receipts").fetchone() == (2,)
    finally:
        for ledger in workers:
            ledger.close()
