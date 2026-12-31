"""Verify the published Basel-Stadt correction in incremental and clean dbt builds."""

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

PROJECT = Path(__file__).resolve().parent
DATA = PROJECT / "data"
PINS = {
    "before": (1, "8fc060fe7d47b0619f06673553a39b15796df06976a4a3ef4f9323aa8e92d65a"),
    "after": (2, "1f720c7e5a438f82e15c7224a97750075995cd2e3e6be2263eb41acf31a4e226"),
}
QUERIES = {
    "observations": """
        select canton, observed_on, cumulative_cases, written_by_run
        from analytics.daily_cases order by canton, observed_on
    """,
    "weeks": """
        select canton, week_start, last_observed_on, observation_count, closing_cases, written_by_run
        from analytics.weekly_close order by canton, week_start
    """,
}
KEY = {"observations": "observed_on", "weeks": "week_start"}


def expect(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def read_release(label, directory=DATA):
    revision, digest = PINS[label]
    manifest = json.loads((directory / "SOURCE.json").read_bytes())["releases"][label]
    raw = (directory / f"{label}.csv").read_bytes()
    if manifest["sha256"] != digest or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"{label}: CSV digest differs from the pinned release")
    records = []
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8"))):
        if (
            row["abbreviation_canton_and_fl"] == "BS"
            and "2020-03-28" <= row["date"] <= "2020-03-31"
        ):
            records.append(
                ("BS", date.fromisoformat(row["date"]), int(row["ncumul_conf"]), revision)
            )
    expect("selected dates", sorted(row[1].day for row in records), [28, 29, 30, 31])
    return records


def stage(db, rows):
    with duckdb.connect(str(db)) as conn:
        conn.execute("begin transaction")
        conn.execute("create schema if not exists landing")
        conn.execute("""
            create or replace table landing.release_window (
                canton varchar not null, observed_on date not null,
                cumulative_cases integer not null, release_number integer not null,
                primary key (canton, observed_on)
            )
        """)
        conn.executemany("insert into landing.release_window values (?, ?, ?, ?)", rows)
        conn.execute("commit")


def build(work, db, label):
    target = work / label
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from dbt.cli.main import cli; cli()",
            "--no-use-colors",
            "--log-path",
            str(work / "logs"),
            "build",
            "--profiles-dir",
            str(PROJECT.parent),
            "--target-path",
            str(target),
        ],
        cwd=PROJECT,
        env={**os.environ, "DBT_ANALYTICS_DB": os.path.relpath(db, PROJECT)},
        check=True,
        timeout=120,
    )
    artifact = json.loads((target / "run_results.json").read_bytes())
    counts = Counter(item["status"] for item in artifact["results"])
    expect(f"{label} dbt build", counts, {"success": 2, "pass": 6})
    return artifact["metadata"]["invocation_id"]


def state(db):
    values = {}
    markers = {}
    with duckdb.connect(str(db), read_only=True) as conn:
        for grain, query in QUERIES.items():
            cursor = conn.execute(query)
            columns = [column[0] for column in cursor.description]
            values[grain], markers[grain] = [], {}
            for record in cursor.fetchall():
                row = dict(zip(columns, record, strict=True))
                marker = row.pop("written_by_run")
                for field, value in row.items():
                    if isinstance(value, date):
                        row[field] = value.isoformat()
                markers[grain][row[KEY[grain]]] = marker
                values[grain].append(row)
    return values, markers


def changes(before, after):
    result = {}
    for grain, measure in (("observations", "cumulative_cases"), ("weeks", "closing_cases")):
        key = KEY[grain]
        previous = {(r["canton"], r[key]): r for r in before[grain]}
        current = {(r["canton"], r[key]): r for r in after[grain]}
        result[grain] = []
        unchanged = 0
        for identity in sorted(previous.keys() & current.keys()):
            old, new = previous[identity], current[identity]
            if old == new:
                unchanged += 1
            else:
                result[grain].append(
                    {
                        "canton": identity[0],
                        key: identity[1],
                        "from": old[measure],
                        "to": new[measure],
                        "delta": new[measure] - old[measure],
                    }
                )
        result[f"unchanged_{grain}"] = unchanged
        if grain == "observations":
            result["new_observations"] = len(current.keys() - previous.keys())
            result["removed_observations"] = len(previous.keys() - current.keys())
    return result


def verify():
    oracle = json.loads((DATA / "EXPECTED.json").read_bytes())
    before = read_release("before")
    after = read_release("after")
    scratch = PROJECT / ".dbt"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="verify-", dir=scratch) as temp:
        work = Path(temp)
        db = work / "incremental.duckdb"
        stage(db, before)
        first_run = build(work, db, "baseline")
        old_values, old_markers = state(db)
        expect("baseline report", old_values, oracle["before"])

        stage(db, after)
        new_run = build(work, db, "corrected")
        new_values, new_markers = state(db)
        expect("corrected report", new_values, oracle["after"])
        measured = changes(old_values, new_values)
        expect("measured deltas and unchanged counts", measured, oracle["changes"])
        for grain, markers in old_markers.items():
            changed = {row[KEY[grain]] for row in oracle["changes"][grain]}
            expect(f"{grain} baseline markers", set(markers.values()), {first_run})
            expected_markers = {key: new_run if key in changed else first_run for key in markers}
            expect(f"{grain} changed keys only", new_markers[grain], expected_markers)

        build(work, db, "replay")
        expect("replay values and write markers", state(db), (new_values, new_markers))
        stage(db, before)
        build(work, db, "stale")
        expect("stale delivery values and write markers", state(db), (new_values, new_markers))

        clean = work / "clean.duckdb"
        stage(clean, after)
        build(work, clean, "clean")
        clean_values, _ = state(clean)
        expect("clean rebuild matches incremental", clean_values, new_values)

    print(json.dumps({"builds": 5, "tests_per_build": 6, "changes": measured}, indent=2))


if __name__ == "__main__":
    verify()
