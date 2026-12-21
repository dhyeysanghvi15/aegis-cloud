"""Reproduce Aegis data, model outputs, and stress tests."""

import argparse
import json
from pathlib import Path

from .charges import deliveries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    generate = sub.add_parser("generate", help="Write synthetic hourly deliveries")
    generate.add_argument("--out", type=Path, required=True)
    build = sub.add_parser("build", help="Reconcile, analyze and optimize")
    build.add_argument("--output", type=Path, default=Path("web/public/snapshot.json"))
    build.add_argument("--database", action="store_true")
    args = parser.parse_args()
    if args.cmd == "generate":
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8") as fp:
            for row in deliveries():
                print(json.dumps(row, separators=(",", ":")), file=fp)
        return
    from .snapshot import build as snapshot

    rows = None
    if args.database:
        import os

        import psycopg

        from .worker import rows as read_rows

        with psycopg.connect(os.environ["DATABASE_URL"]) as db:
            rows = list(read_rows(db))
    data = snapshot(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"quality": data["quality"], "plan": data["plan"]}))


if __name__ == "__main__":
    main()
