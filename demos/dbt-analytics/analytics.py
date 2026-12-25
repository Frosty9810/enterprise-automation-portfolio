"""Export and verify the synthetic DuckDB analytics mart with SQL queries."""

import argparse
import csv
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

PROJECT = Path(__file__).resolve().parent
BI_QUERY = """
select billed_on, account_id, account_name, segment, invoice_count, billed_cents, paid_cents
from daily_account_billing
order by billed_on, account_id
"""
COLUMNS = (
    "billed_on",
    "account_id",
    "account_name",
    "segment",
    "invoice_count",
    "billed_cents",
    "paid_cents",
)
INITIAL = [
    ("2025-01-04", "ACC-01", "Juniper Studio", "small_business", 1, 10000, 10000),
    ("2025-01-05", "ACC-02", "Harbor Workshop", "mid_market", 1, 7500, 0),
]
LATE = [
    ("2025-01-02", "ACC-01", "Juniper Studio", "small_business", 1, 2500, 2500),
    INITIAL[0],
    ("2025-01-05", "ACC-02", "Harbor Workshop", "mid_market", 1, 7000, 7000),
]


def expect(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def export(db, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db), read_only=True) as conn:
        conn.execute("set schema = 'analytics'")
        conn.sql(BI_QUERY).write_csv(str(output), header=True)


def check_snapshot(db, expected_rows, expected_totals):
    with duckdb.connect(str(db), read_only=True) as conn:
        conn.execute("set schema = 'analytics'")
        rows = [tuple([row[0].isoformat(), *row[1:]]) for row in conn.execute(BI_QUERY).fetchall()]
        totals = conn.execute(
            """
            select count(*), count(distinct invoice_id), sum(amount_cents),
                   sum(case when status = 'paid' then amount_cents else 0 end)
            from fct_invoice
            """
        ).fetchone()
    expect("mart rows", rows, expected_rows)
    expect("fact count, unique keys, billed cents and paid cents", totals, expected_totals)


def build(work, db, label, batch, bad=False):
    target = work / label
    process = subprocess.run(
        [
            sys.executable,
            "-c",
            "from dbt.cli.main import cli; cli()",
            "--no-use-colors",
            "--log-path",
            str(work / "logs"),
            "build",
            "--profiles-dir",
            str(PROJECT),
            "--target-path",
            str(target),
            "--vars",
            json.dumps({"billing_batch": batch, "bad_input": bad}),
        ],
        cwd=PROJECT,
        env={**os.environ, "DBT_ANALYTICS_DB": str(db)},
        check=False,
    )
    expect(f"{label} exit status", process.returncode, 1 if bad else 0)
    results = json.loads((target / "run_results.json").read_text(encoding="utf-8"))["results"]
    print(f"{label}: {dict(Counter(item['status'] for item in results))}", flush=True)
    return results


def verify(output):
    with TemporaryDirectory(prefix="dbt-analytics-") as temp:
        work = Path(temp)
        db = work / "analytics.duckdb"
        build(work, db, "initial", 1)
        check_snapshot(db, INITIAL, (2, 2, 17500, 10000))

        build(work, db, "late", 2)
        check_snapshot(db, LATE, (3, 3, 19500, 19500))
        baseline = work / "late.csv"
        export(db, baseline)

        build(work, db, "replay", 2)
        check_snapshot(db, LATE, (3, 3, 19500, 19500))
        replay = work / "replay.csv"
        export(db, replay)
        expect("export bytes after replay", replay.read_bytes(), baseline.read_bytes())
        with replay.open(newline="", encoding="utf-8") as handle:
            expect(
                "CSV headers and rows",
                list(csv.reader(handle)),
                [list(COLUMNS), *[[str(value) for value in row] for row in LATE]],
            )

        results = build(work, db, "invalid", 2, bad=True)
        failures = {item["unique_id"].split(".")[2] for item in results if item["status"] == "fail"}
        expect(
            "incorrect input test failures",
            failures,
            {
                "billing_status_allowed",
                "billing_value_domain",
                "billing_version_conflicts",
                "not_null_stg_billing_deliveries_billed_on",
                "billing_account_exists",
                "unique_stg_billing_deliveries_delivery_id",
            },
        )
        statuses = {item["unique_id"]: item["status"] for item in results}
        expect(
            "invalid batch blocked the fact merge",
            statuses["model.dbt_analytics.fct_invoice"],
            "skipped",
        )
        check_snapshot(db, LATE, (3, 3, 19500, 19500))
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(replay.read_bytes())
    print(
        "PASS: late arrival, version precedence, replay, CSV contents, and invalid input isolation."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify").add_argument("--output", type=Path)
    exporter = commands.add_parser("export")
    exporter.add_argument("--db", type=Path, required=True)
    exporter.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "verify":
        verify(args.output)
    else:
        export(args.db, args.output)
