"""Compare a complete PostgreSQL v2 report with an independent SQLite JSON query."""

import argparse
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SNAPSHOTS = (
    ("2025-01", ".", "4d9deea28a699beb2d2ca09cebb4d3fa9850955748a46bc2fae3ec8acd48044f"),
    ("2025-02", "february", "dcc5dfe2821f9e5bfe1d827b32f4b87507356e2459583db220b3effcd82e94f3"),
)


def reference_report(root=ROOT):
    checkpoints = []
    observations = []
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        for month, directory, digest in SNAPSHOTS:
            raw = (root / directory / "snapshot.geojson").read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"snapshot bytes changed for {month}")
            rows = db.execute(
                """
                SELECT ? AS month, ? AS batch, key AS record_index,
                       json_extract(value, '$.id') AS event_id,
                       json_extract(value, '$.properties.updated') AS updated,
                       json_extract(value, '$.properties.sig') AS significance
                FROM json_each(?, '$.features')
                ORDER BY event_id
                """,
                (month, digest, raw.decode("utf-8")),
            ).fetchall()
            checkpoints.append({"month": month, "batch": digest, "row_count": len(rows)})
            observations.extend(dict(row) for row in rows)
    return {"contract_version": 2, "checkpoints": checkpoints, "observations": observations}


def verify(report):
    expected = reference_report()
    if not isinstance(report, dict) or report.keys() != expected.keys():
        raise ValueError("unexpected report fields")
    for field, value in expected.items():
        # Serialized comparison keeps booleans, integers and floats distinct.
        if json.dumps(report[field], sort_keys=True) != json.dumps(value, sort_keys=True):
            raise ValueError(f"PostgreSQL report differs from SQLite in {field}")
    return {"verified": True, "checkpoints": 2, "observations": len(expected["observations"])}


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field in report")
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", nargs="?", type=Path, help="UTF-8 report file (default: stdin)")
    args = parser.parse_args()
    try:
        raw = args.report.read_text(encoding="utf-8-sig") if args.report else sys.stdin.read()
        print(json.dumps(verify(json.loads(raw, object_pairs_hook=unique_fields))))
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
