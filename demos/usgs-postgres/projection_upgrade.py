"""Recover USGS significance for two already-receipted monthly snapshots."""

import argparse
import json
from pathlib import Path

import event_time
import pipeline
import psycopg

VERSION = 2
# Changing either source changes the contract. A refresh requires a new plan.
BATCHES = {
    "january": "4d9deea28a699beb2d2ca09cebb4d3fa9850955748a46bc2fae3ec8acd48044f",
    "february": "dcc5dfe2821f9e5bfe1d827b32f4b87507356e2459583db220b3effcd82e94f3",
}


def inputs():
    result = []
    for name, digest in BATCHES.items():
        start, end, directory, url = event_time.WINDOWS[name]
        records, source = pipeline.load_snapshot(directory, url=url)
        if source["sha256"] != digest:
            raise ValueError(f"{name}: source differs from the pinned version {VERSION} batch")
        event_time.check_window(records, start, end)
        result.append((start.strftime("%Y-%m"), records, source))
    return result


def significance(record, batch, index):
    value = record["properties"].get("sig")
    if value is not None and (type(value) is not int or not -(2**63) <= value < 2**63):
        raise ValueError(f"{batch} record {index} ({record['id']}): expected integer or null sig")
    return value


def plan_exists(db):
    return db.execute("SELECT to_regclass('significance_plan') AS name").fetchone()["name"]


def verify_plan(db):
    row = db.execute("SELECT * FROM significance_plan WHERE singleton").fetchone()
    if row is None or row["contract_version"] != VERSION:
        raise ValueError("missing or unsupported stored contract version")
    if (row["january_batch"], row["february_batch"]) != tuple(BATCHES.values()):
        raise ValueError("stored plan differs from the pinned source batches")


def checkpoints(db):
    return db.execute(
        "SELECT month, batch, row_count FROM significance_checkpoints "
        "WHERE contract_version = %s ORDER BY month",
        (VERSION,),
    ).fetchall()


def step():
    verified = inputs()
    with pipeline.connect() as db:
        # Serialize initial DDL and all writers, even when no plan row exists yet.
        db.execute("SELECT pg_advisory_xact_lock(87301, 2)")
        if not db.execute("SELECT to_regclass('batches') AS name").fetchone()["name"]:
            raise ValueError("install v1 and backfill January and February before upgrading")
        for month, records, source in verified:
            saved = pipeline.receipt(db, source["sha256"])
            if (
                saved is None
                or saved["source"] != source
                or saved["quarantined"]
                or [r["feature_id"] for r in saved["records"]] != [r["id"] for r in records]
            ):
                raise ValueError(f"{month}: missing or incompatible v1 batch receipt")
        if not plan_exists(db):
            db.execute(Path(__file__).with_name("projection_v2.sql").read_text(encoding="utf-8"))
            db.execute(
                "INSERT INTO significance_plan VALUES (true, %s, %s, %s)",
                (VERSION, *BATCHES.values()),
            )
        verify_plan(db)
        done = {row["batch"] for row in checkpoints(db)}
        for month, records, source in verified:
            batch = source["sha256"]
            if batch in done:
                continue
            with db.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO significance_observations "
                    "(contract_version, batch, record_index, event_id, updated, significance) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        (
                            VERSION,
                            batch,
                            i,
                            r["id"],
                            r["properties"]["updated"],
                            significance(r, batch, i),
                        )
                        for i, r in enumerate(records)
                    ),
                )
            db.execute(
                "INSERT INTO significance_checkpoints VALUES (%s, %s, %s, %s)",
                (VERSION, month, batch, len(records)),
            )
            break
        return {"contract_version": VERSION, "checkpoints": checkpoints(db)}


def inspect(*, report=False):
    with pipeline.connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        done = []
        if plan_exists(db):
            verify_plan(db)
            done = checkpoints(db)
        result = {"contract_version": VERSION, "checkpoints": done}
        if report:
            if [r["batch"] for r in done] != list(BATCHES.values()):
                raise ValueError("report incomplete: resume until both batches are checkpointed")
            result["observations"] = db.execute(
                "SELECT c.month, o.batch, o.record_index, o.event_id, o.updated, o.significance "
                "FROM significance_observations o JOIN significance_checkpoints c "
                "USING (contract_version, batch) WHERE o.contract_version = %s "
                'ORDER BY c.month, o.event_id COLLATE "C"',
                (VERSION,),
            ).fetchall()
        return result


def run(command):
    if command == "step":
        return step()
    if command == "resume":
        result = step()
        while len(result["checkpoints"]) < len(BATCHES):
            result = step()
        return result
    return inspect(report=command == "report")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("step", "status", "resume", "report"))
    args = parser.parse_args()
    try:
        result = run(args.command)
    except (KeyError, ValueError, OSError, psycopg.Error) as exc:
        parser.exit(1, f"USGS projection: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
