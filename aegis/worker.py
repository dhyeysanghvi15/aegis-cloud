"""Validate keyed Kafka deliveries, persist a replay-safe ledger, or reconcile a run."""

import argparse
import json
import logging
import os
import signal
import sys
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg
from confluent_kafka import Consumer, KafkaException, TopicPartition
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from prometheus_client import Counter as MetricCounter
from psycopg.rows import dict_row

from .charges import END, SIZE, START, identity

COLUMNS = (
    "event_id",
    "workload",
    "cloud",
    "account",
    "region",
    "service",
    "day",
    "hour",
    "cost_cents",
    "revenue_cents",
    "units",
)
FIELDS = frozenset(COLUMNS)
PROFILES = {p["workload"]: p for p in map(identity, range(12))}
TOPIC = os.getenv("KAFKA_TOPIC", "aegis-charges")
OUTCOMES = ("accepted", "duplicate", "invalid", "conflict")
RECORDS = MetricCounter("aegis_ledger_records", "New database receipts by disposition", ["outcome"])
for label in OUTCOMES:
    RECORDS.labels(label)
LAST_COMMIT = Gauge(
    "aegis_ledger_last_commit_timestamp_seconds", "Last successful Kafka offset commit"
)
RETRIES = MetricCounter("aegis_ledger_retries", "PostgreSQL transaction retries")

SCHEMA = """
CREATE TABLE IF NOT EXISTS charges (
    event_id text PRIMARY KEY,
    workload text NOT NULL,
    cloud text NOT NULL CHECK (cloud IN ('AWS','Azure')),
    account text NOT NULL,
    region text NOT NULL,
    service text NOT NULL,
    day date NOT NULL,
    hour integer NOT NULL CHECK (hour BETWEEN 0 AND 23),
    cost_cents bigint NOT NULL CHECK (cost_cents >= 0),
    revenue_cents bigint NOT NULL CHECK (revenue_cents >= 0),
    units bigint NOT NULL CHECK (units > 0),
    UNIQUE (workload, day, hour)
);
CREATE TABLE IF NOT EXISTS ledger_receipts (
    topic text NOT NULL,
    partition_id integer NOT NULL,
    kafka_offset bigint NOT NULL,
    message_key bytea,
    payload_hash bytea,
    event_id text REFERENCES charges(event_id),
    outcome text NOT NULL CHECK (outcome IN ('accepted','duplicate','invalid','conflict')),
    reason text,
    evidence bytea,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (topic, partition_id, kafka_offset),
    CHECK ((outcome = 'invalid') = (event_id IS NULL)),
    CHECK ((outcome IN ('invalid','conflict')) = (reason IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS first_receipt ON ledger_receipts(event_id)
    WHERE outcome = 'accepted';
CREATE OR REPLACE VIEW ledger_duplicates AS
    SELECT * FROM ledger_receipts WHERE outcome = 'duplicate';
CREATE OR REPLACE VIEW ledger_quarantine AS
    SELECT * FROM ledger_receipts WHERE outcome IN ('invalid','conflict');
"""


def init(conn):
    with conn.transaction():
        # PostgreSQL's table-if-missing check is not atomic across cold workers.
        conn.execute("SELECT pg_advisory_xact_lock(304271188)")
        conn.execute(SCHEMA)
        conn.execute(
            "CREATE TEMP TABLE IF NOT EXISTS candidates (LIKE charges) ON COMMIT DELETE ROWS"
        )


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def decode(raw: bytes | None) -> dict:
    if raw is None:
        raise ValueError("tombstone")
    if len(raw) > 512 * 1024:
        raise ValueError("oversized")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
    except (ValueError, RecursionError):
        raise ValueError("malformed JSON") from None
    if type(obj) is not dict or obj.keys() != FIELDS:
        raise ValueError("unexpected fields")
    if any(type(obj[k]) is not str for k in COLUMNS[:7]):
        raise ValueError("non-string dimension")
    profile = PROFILES.get(obj["workload"])
    if profile is None or any(obj[k] != profile[k] for k in COLUMNS[1:6]):
        raise ValueError("unknown workload identity")
    try:
        day = date.fromisoformat(obj["day"])
    except ValueError:
        raise ValueError("invalid date") from None
    if day.isoformat() != obj["day"] or not START <= day <= END:
        raise ValueError("date outside corpus")
    for k in COLUMNS[7:]:
        n = obj[k]
        # JSON booleans become Python int subclasses. Money requires exact integers.
        if type(n) is not int or not 0 <= n <= 2**63 - 1:
            raise ValueError(f"invalid {k}")
    if obj["hour"] > 23 or obj["units"] == 0:
        raise ValueError("invalid hour or units")
    if obj["event_id"] != f"{obj['workload']}:{day}:{obj['hour']:02}":
        raise ValueError("event identity mismatch")
    return obj


def rows(conn, ids=None) -> list[dict]:
    query = "SELECT * FROM charges"
    with conn.cursor(row_factory=dict_row) as cur:
        if ids is None:
            cur.execute(query + " ORDER BY event_id")
        else:
            cur.execute(query + " WHERE event_id = ANY(%s)", (list(ids),))
        return [{**row, "day": row["day"].isoformat()} for row in cur]


@dataclass(frozen=True)
class Delivery:
    partition: int
    offset: int
    key: bytes | None
    value: bytes | None

    def digest(self):
        return sha256(self.value).digest() if self.value is not None else None


def _new_deliveries(conn, topic, batch):
    """A repeated offset is an acknowledgement retry, not a new delivery."""
    offsets = defaultdict(list)
    for msg in batch:
        offsets[msg.partition].append(msg.offset)
    known = {}
    for partition, positions in offsets.items():
        for offset, key, digest in conn.execute(
            """SELECT kafka_offset, message_key, payload_hash FROM ledger_receipts
               WHERE topic=%s AND partition_id=%s AND kafka_offset BETWEEN %s AND %s""",
            (topic, partition, min(positions), max(positions)),
        ):
            known[partition, offset] = (key, digest)
    for msg in batch:
        address = (msg.partition, msg.offset)
        signature = (msg.key, msg.digest())
        if address in known:
            if known[address] != signature:
                raise RuntimeError("Kafka coordinate reused with different content")
            continue
        known[address] = signature
        yield msg, signature[1]


def _canonical(conn, candidates):
    """Insert at most one immutable row per ID, even across competing consumers."""
    if not candidates:
        return set(), {}
    with conn.cursor().copy("COPY pg_temp.candidates FROM STDIN") as copier:
        for data in candidates.values():
            copier.write_row(tuple(data[k] for k in COLUMNS))
    inserted = {
        r[0]
        for r in conn.execute(
            """INSERT INTO charges SELECT * FROM pg_temp.candidates ORDER BY event_id
           ON CONFLICT (event_id) DO NOTHING RETURNING event_id"""
        )
    }
    existing = candidates.keys() - inserted
    if existing:
        candidates.update({r["event_id"]: r for r in rows(conn, existing)})
    return inserted, candidates


def persist(conn, topic: str, batch: list[Delivery]) -> Counter:
    """Commit receipts, immutable charges and rejected bytes in one transaction."""
    if not conn.autocommit:
        raise ValueError("persist needs an autocommit connection to own its transaction")
    counts = Counter()
    with conn.transaction():
        items, candidates = [], {}
        for msg, digest in _new_deliveries(conn, topic, batch):
            try:
                row = decode(msg.value)
                if msg.key != row["event_id"].encode():
                    raise ValueError("Kafka key mismatch")
            except ValueError as exc:
                items.append((msg, digest, None, str(exc)))
            else:
                candidates.setdefault(row["event_id"], row)
                items.append((msg, digest, row, None))

        first, canonical = _canonical(conn, candidates)
        with conn.cursor().copy(
            """COPY ledger_receipts (topic, partition_id, kafka_offset, message_key,
               payload_hash, event_id, outcome, reason, evidence) FROM STDIN"""
        ) as copier:
            for msg, digest, row, error in items:
                event_id = row["event_id"] if row else None
                if error:
                    outcome = "invalid"
                elif row != canonical[event_id]:
                    outcome, error = "conflict", "immutable charge changed"
                elif event_id in first:
                    outcome = "accepted"
                    first.remove(event_id)
                else:
                    outcome = "duplicate"
                counts[outcome] += 1
                copier.write_row(
                    (
                        topic,
                        msg.partition,
                        msg.offset,
                        msg.key,
                        digest,
                        event_id,
                        outcome,
                        error,
                        msg.value if error else None,
                    )
                )
    return counts


def verify(conn, topic, source, passes):
    """Compare full rows, receipt multiplicities, keyed routing and quarantine integrity."""
    expected, signatures = {}, Counter()
    for line in source:
        raw = line.removesuffix(b"\n").removesuffix(b"\r")
        digest = sha256(raw).digest()
        try:
            row = decode(raw)
        except ValueError:
            signatures[digest, None, "invalid"] += passes
            continue
        event_id = row["event_id"]
        if event_id not in expected:
            expected[event_id] = row
            signatures[digest, event_id, "accepted"] += 1
            signatures[digest, event_id, "duplicate"] += passes - 1
        elif expected[event_id] == row:
            signatures[digest, event_id, "duplicate"] += passes
        else:
            signatures[digest, event_id, "conflict"] += passes
    if passes < 1 or len(expected) != SIZE:
        raise ValueError(f"need a complete {SIZE}-charge reference and positive pass count")
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        actual = {r["event_id"]: r for r in rows(conn)}
        receipts = Counter(
            conn.execute(
                "SELECT payload_hash, event_id, outcome FROM ledger_receipts WHERE topic=%s",
                (topic,),
            )
        )
        corrupt = conn.execute(
            """SELECT count(*) FROM ledger_receipts WHERE topic=%s AND (
               (event_id IS NOT NULL AND message_key IS DISTINCT FROM convert_to(event_id,'UTF8'))
               OR (outcome IN ('invalid','conflict') AND sha256(evidence) IS DISTINCT FROM payload_hash)
            )""",
            (topic,),
        ).fetchone()[0]
    missing = expected.keys() - actual.keys()
    extra = actual.keys() - expected.keys()
    changed = sum(expected[k] != actual[k] for k in expected.keys() & actual.keys())
    result = {k: 0 for k in OUTCOMES}
    for (_, _, outcome), n in receipts.items():
        result[outcome] += n
    result.update(
        unique=len(actual),
        received=receipts.total(),
        missing=len(missing),
        extra=len(extra),
        changed=changed,
        corrupt_receipts=corrupt,
        missing_receipts=(signatures - receipts).total(),
        extra_receipts=(receipts - signatures).total(),
    )
    if missing or extra or changed or corrupt or signatures != receipts:
        raise ValueError("reconciliation failed: " + json.dumps(result, sort_keys=True))
    return result


class Ledger:
    """Reconnect after transient PostgreSQL errors. Never poll past a failed batch."""

    def __init__(self):
        self.conn = None

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def write(self, batch):
        for attempt in range(5):
            try:
                if self.conn is None:
                    self.conn = psycopg.connect(
                        os.environ["DATABASE_URL"],
                        autocommit=True,
                        connect_timeout=4,
                    )
                    self.conn.execute("SET statement_timeout=15000; SET lock_timeout=5000")
                    init(self.conn)
                if batch:
                    return persist(self.conn, TOPIC, batch)
                self.conn.execute("SELECT 1")
                return Counter()
            except (
                psycopg.OperationalError,
                psycopg.errors.UniqueViolation,
                psycopg.errors.LockNotAvailable,
            ) as exc:
                self.close()
                if attempt == 4:
                    raise
                RETRIES.inc()
                logging.warning("PostgreSQL retry %d/4 after %s", attempt + 1, type(exc).__name__)
                time.sleep(0.25 * 2**attempt)


def process(consumer, ledger, batch):
    checkpoints = {}
    for msg in batch:
        checkpoints[msg.partition] = max(checkpoints.get(msg.partition, 0), msg.offset + 1)
    counts = ledger.write(batch)
    for outcome, n in counts.items():
        RECORDS.labels(outcome).inc(n)
    # Any uncertain offset commit ends the process. The next owner may safely
    # re-read these coordinates because their receipts are already durable.
    committed = consumer.commit(
        offsets=[TopicPartition(TOPIC, p, n) for p, n in checkpoints.items()],
        asynchronous=False,
    )
    if not committed or {r.partition: r.offset for r in committed if not r.error} != checkpoints:
        raise RuntimeError("partial or failed Kafka offset commit")
    LAST_COMMIT.set_to_current_time()


class Health(BaseHTTPRequestHandler):
    assigned = False
    heartbeat = 0.0

    def do_GET(self):
        if self.path == "/metrics":
            status, data, content = 200, generate_latest(), CONTENT_TYPE_LATEST
        elif self.path == "/healthz":
            ready = self.assigned and time.monotonic() - self.heartbeat < 15
            status, data, content = (
                (200 if ready else 503),
                (b"ready\n" if ready else b"waiting\n"),
                "text/plain",
            )
        else:
            self.send_error(404)
            return
        self.send_response(status)
        self.send_header("Content-Type", content)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def consume():
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    ledger = Ledger()
    consumer = Consumer(
        {
            "bootstrap.servers": os.getenv("KAFKA_BROKERS", "127.0.0.1:9092"),
            "group.id": os.getenv("KAFKA_GROUP", "aegis-ledger"),
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
            "auto.offset.reset": "earliest",
            "allow.auto.create.topics": False,
            "queued.max.messages.kbytes": 16384,
            "max.poll.interval.ms": 180000,
            "session.timeout.ms": 10000,
            "socket.timeout.ms": 10000,
        }
    )

    def assigned(_client, partitions):
        Health.assigned = bool(partitions)

    def revoked(*_args):
        Health.assigned = False

    with ThreadingHTTPServer(("0.0.0.0", 9091), Health) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            ledger.write([])
            Health.heartbeat = time.monotonic()
            consumer.subscribe([TOPIC], on_assign=assigned, on_revoke=revoked, on_lost=revoked)
            while not stop.is_set():
                messages = consumer.consume(1000, timeout=0.5)
                batch = []
                for msg in messages:
                    if msg.error():
                        raise KafkaException(msg.error())
                    batch.append(Delivery(msg.partition(), msg.offset(), msg.key(), msg.value()))
                if batch:
                    process(consumer, ledger, batch)
                elif time.monotonic() - Health.heartbeat > 4:
                    ledger.write([])
                else:
                    continue
                Health.heartbeat = time.monotonic()
        finally:
            Health.assigned = False
            consumer.close()
            ledger.close()
            server.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("consume", help="Consume charges and serve metrics on port 9091")
    commands.add_parser("init", help="Create the PostgreSQL tables")
    check = commands.add_parser("verify", help="Reconcile a full reference NDJSON stream on stdin")
    check.add_argument(
        "--passes", type=int, default=1, help="Number of times that reference was published"
    )
    args = parser.parse_args()
    if args.command == "consume":
        consume()
        return
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if args.command == "init":
            init(conn)
        else:
            try:
                result = verify(conn, TOPIC, sys.stdin.buffer, args.passes)
            except ValueError as exc:
                parser.error(str(exc))
            print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
