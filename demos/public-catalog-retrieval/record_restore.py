"""Restore three native tables, check every field/type/key, inject faults and retry.

The two restore times measure pg_restore subprocess execution only. Source loading,
cluster startup, reconciliation and failure injections are outside those intervals.
"""

import csv
import hashlib
import io
import json
import sys
from pathlib import Path
from time import perf_counter

DEMO = Path(__file__).resolve().parent
RECORDS = DEMO / "inputs" / "records"
sys.path.insert(0, str(DEMO.parent / "postgres-restore"))
from drill import Cluster, restore, workspace  # noqa: E402

SCHEMA = """
CREATE TABLE treasury (
    code text PRIMARY KEY CHECK (code ~ '^[0-9]{3}$'),
    name text NOT NULL, abbreviation text NOT NULL
);
CREATE TABLE census (
    fips text PRIMARY KEY CHECK (fips ~ '^[0-9]{2}$'),
    name text NOT NULL, postal text NOT NULL,
    gnis text NOT NULL CHECK (gnis ~ '^[0-9]{8}$')
);
CREATE TABLE ecb (
    series text NOT NULL, date date NOT NULL, currency text NOT NULL,
    base text NOT NULL CHECK (base = 'EUR'),
    value numeric NOT NULL CHECK (value > 0 AND value < 'Infinity'::numeric),
    PRIMARY KEY (series, date)
)
"""
COLUMNS = {
    "treasury": ("code", "name", "abbreviation"),
    "census": ("fips", "name", "postal", "gnis"),
    "ecb": ("series", "date", "currency", "base", "value"),
}
KEYS = {"treasury": ("code",), "census": ("fips",), "ecb": ("series", "date")}
# PostgreSQL 17's catalog representation of the five publisher-field rules.
CHECKS = {
    ("treasury", "treasury_code_check"): "(code ~ '^[0-9]{3}$'::text)",
    ("census", "census_fips_check"): "(fips ~ '^[0-9]{2}$'::text)",
    ("census", "census_gnis_check"): "(gnis ~ '^[0-9]{8}$'::text)",
    ("ecb", "ecb_base_check"): "(base = 'EUR'::text)",
    ("ecb", "ecb_value_check"): "((value > (0)::numeric) AND (value < 'Infinity'::numeric))",
}
INVALID_CODE = "UPDATE treasury SET code = '0X2' WHERE code = '012'"
INVALID_BASE = "UPDATE ecb SET base = 'USD' WHERE currency = 'JPY'"
INVALID_WRITES = {
    "agency code contains a letter": ("treasury_code_check", INVALID_CODE),
    "FIPS code has three digits": (
        "census_fips_check",
        "UPDATE census SET fips = '002' WHERE fips = '02'",
    ),
    "GNIS code loses its leading digit": (
        "census_gnis_check",
        "UPDATE census SET gnis = right(gnis, 7) WHERE fips = '02'",
    ),
    "rate uses a different base currency": ("ecb_base_check", INVALID_BASE),
    "rate is zero": ("ecb_value_check", "UPDATE ecb SET value = 0 WHERE currency = 'USD'"),
    "rate is negative": ("ecb_value_check", "UPDATE ecb SET value = -1 WHERE currency = 'USD'"),
    "rate is NaN": ("ecb_value_check", "UPDATE ecb SET value = 'NaN' WHERE currency = 'USD'"),
    "rate is infinite": (
        "ecb_value_check",
        "UPDATE ecb SET value = 'Infinity' WHERE currency = 'USD'",
    ),
}
FAULTS = """
UPDATE treasury SET abbreviation = 'DOT' WHERE code = '089';
UPDATE census SET name = CASE fips WHEN '02' THEN 'Hawaii' ELSE 'Alaska' END
  WHERE fips IN ('02', '15');
UPDATE ecb SET value = 163.25
  WHERE series = 'EXR.D.JPY.EUR.SP00.A' AND date = DATE '2025-06-30'
"""
EXPECTED_FAULTS = {
    ("treasury", "089", "abbreviation"),
    ("census", "02", "name"),
    ("census", "15", "name"),
    ("ecb", "EXR.D.JPY.EUR.SP00.A/2025-06-30", "value"),
}


class RecordDrift(ValueError):
    """Every discrepancy found by the normal verification path."""

    def __init__(self, counts, changes):
        super().__init__(f"source discrepancies: {changes}")
        self.counts = counts
        self.changes = changes


class SchemaDrift(ValueError):
    """A restored table lost part of its native SQL contract."""


def verify_schema(server):
    result = server.sql("""
        COPY (
            SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
                   a.attnotnull, coalesce(pg_get_constraintdef(k.oid), '')
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid
            LEFT JOIN pg_constraint k ON k.conrelid = c.oid AND k.contype = 'p'
            WHERE n.nspname = 'public' AND c.relname IN ('treasury', 'census', 'ecb')
              AND a.attnum > 0 AND NOT a.attisdropped
            ORDER BY c.relname, a.attnum
        ) TO STDOUT WITH CSV
    """)
    actual = list(csv.reader(io.StringIO(result.decode("utf-8"))))
    for table, columns in COLUMNS.items():
        rows = [row for row in actual if row[0] == table]
        if [row[1] for row in rows] != list(columns):
            raise SchemaDrift(f"{table}: column names or order differ")
        for _, column, sql_type, not_null, primary_key in rows:
            expected_type = {"date": "date", "value": "numeric"}.get(column, "text")
            if sql_type != expected_type or not_null != "t":
                raise SchemaDrift(f"{table}.{column}: type or nullability differs")
            if primary_key != f"PRIMARY KEY ({', '.join(KEYS[table])})":
                raise SchemaDrift(f"{table}: primary key differs")
    result = server.sql("""
        COPY (
            SELECT c.relname, k.conname, k.convalidated, pg_get_expr(k.conbin, k.conrelid)
            FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname IN ('treasury','census','ecb')
              AND k.contype = 'c'
        ) TO STDOUT WITH CSV
    """)
    checks = {
        (table, name): (valid, expression)
        for table, name, valid, expression in csv.reader(io.StringIO(result.decode("utf-8")))
    }
    for (table, name), expression in CHECKS.items():
        actual = checks.get((table, name))
        if actual != ("t", expression):
            raise SchemaDrift(f"{table}.{name}: expected validated CHECK, found {actual}")


def probe_write(server, statement):
    # pgsql records the exact constraint on SQLSTATE 23514. Other database errors propagate.
    return (
        server.sql(f"""
        BEGIN;
        CREATE TEMP TABLE probe_result (outcome text NOT NULL);
        DO $probe$
        DECLARE rule_name text;
        BEGIN
            {statement};
            INSERT INTO probe_result VALUES ('accepted');
        EXCEPTION WHEN check_violation THEN
            GET STACKED DIAGNOSTICS rule_name = CONSTRAINT_NAME;
            INSERT INTO probe_result VALUES (rule_name);
        END $probe$;
        SELECT outcome FROM probe_result;
        ROLLBACK
    """)
        .decode()
        .strip()
    )


def project_native_rows():
    directory = RECORDS / "captures"
    manifest = json.loads((directory / "capture.json").read_bytes())

    def read(name):
        raw = (directory / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest[name]["sha256"]:
            raise ValueError(f"capture digest differs for {name}")
        return raw.decode("utf-8")

    agencies = json.loads(read("treasury.json"))["results"]
    areas = csv.DictReader(io.StringIO(read("census.txt")), delimiter="|")
    rates = [
        (row["KEY"], row["TIME_PERIOD"], row["CURRENCY"], row["CURRENCY_DENOM"], row["OBS_VALUE"])
        for day in ("2025-01-06", "2025-06-30")
        for row in csv.DictReader(io.StringIO(read(f"ecb-{day}.csv")))
    ]
    return {
        "treasury": [
            (row["toptier_code"], row["agency_name"], row["abbreviation"])
            for row in agencies
            if row["toptier_code"] in {"012", "068", "069", "089", "097"}
        ],
        "census": [
            (row["STATE"], row["STATE_NAME"], row["STUSAB"], row["STATENS"])
            for row in areas
            if row["STATE"] in {"02", "06", "11", "15", "72", "78"}
        ],
        "ecb": rates,
    }


def load_source(server):
    server.sql(SCHEMA)
    for table, rows in project_native_rows().items():
        data = io.StringIO(newline="")
        csv.writer(data, lineterminator="\n").writerows(rows)
        server.sql(
            f"COPY {table} ({', '.join(COLUMNS[table])}) FROM STDIN WITH (FORMAT CSV)",
            data=data.getvalue().encode("utf-8"),
        )


def differences(server, expected):
    changed, counts = [], {}
    for table, columns in COLUMNS.items():
        export = server.sql(
            f"COPY (SELECT {', '.join(columns)} FROM {table}) TO STDOUT WITH (FORMAT CSV, HEADER)"
        )
        actual = list(csv.DictReader(io.StringIO(export.decode("utf-8"))))
        counts[table] = len(actual)
        keys = KEYS[table]
        want = {tuple(row[k] for k in keys): row for row in expected[table]}
        got = {tuple(row[k] for k in keys): row for row in actual}
        if len(want) != len(expected[table]) or len(got) != len(actual):
            raise ValueError(f"duplicate record identities in {table}")
        for key in sorted(want.keys() | got.keys()):
            identity = "/".join(key)
            if key not in want or key not in got:
                changed.append((table, identity, "unexpected row" if key in got else "missing row"))
            else:
                changed.extend((table, identity, c) for c in columns if got[key][c] != want[key][c])
    return counts, changed


def reconcile(server, expected):
    verify_schema(server)
    counts, changed = differences(server, expected)
    if changed:
        raise RecordDrift(counts, changed)
    return counts


def exercise_check_loss(server, expected, baseline, table, rule, change, invalid_write, repair):
    server.sql(change)
    counts, changes = differences(server, expected)
    if counts != baseline or changes:
        raise ValueError(f"altering {rule} unexpectedly changed published values")
    if probe_write(server, invalid_write) != "accepted":
        raise ValueError(f"altering {rule} did not expose the intended invalid write")
    try:
        reconcile(server, expected)
    except SchemaDrift as failure:
        if not str(failure).startswith(f"{table}.{rule}: expected validated CHECK"):
            raise
    else:
        raise ValueError(f"reconciliation accepted an altered {rule}")
    server.sql(repair)
    reconcile(server, expected)
    return {
        "constraint": rule,
        "all_values_unchanged": True,
        "invalid_write_accepted_then_rolled_back": True,
    }


def run():
    expected = json.loads((RECORDS / "expected-rows.json").read_bytes())
    with workspace() as work:
        archive = work / "records.dump"
        with Cluster(work / "source").running() as source:
            load_source(source)
            baseline = reconcile(source, expected)
            start = perf_counter()
            source.command(
                "pg_dump", "--format=custom", "--no-owner", "--no-acl", "--file", archive
            )
            dump_seconds = perf_counter() - start
        if (source.pgdata / "postmaster.pid").exists():
            raise RuntimeError("source still running")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        with Cluster(work / "destination").running() as target:
            initial = restore(target, archive, digest)
            first = reconcile(target, expected)
            rejected = {}
            for label, (rule, statement) in INVALID_WRITES.items():
                rejected[label] = probe_write(target, statement)
                if rejected[label] != rule:
                    raise ValueError(f"{label}: expected {rule}, got {rejected[label]}")
            target.sql(FAULTS)
            try:
                reconcile(target, expected)
            except RecordDrift as failure:
                counts_after_edits, changes = failure.counts, failure.changes
            else:
                raise ValueError("verification accepted the deliberately edited records")
            if counts_after_edits != baseline or set(changes) != EXPECTED_FAULTS:
                raise ValueError(f"fault controls did not identify all edited fields: {changes}")
        with Cluster(work / "retry").running() as clean:
            retry = restore(clean, archive, digest)
            second = reconcile(clean, expected)
            if second != first or first != baseline:
                raise ValueError("row counts differ between source, restore or retry")
            version = clean.command("postgres", "--version").decode().strip()
            removed_check = exercise_check_loss(
                clean,
                expected,
                baseline,
                "treasury",
                "treasury_code_check",
                "ALTER TABLE treasury DROP CONSTRAINT treasury_code_check",
                INVALID_CODE,
                "ALTER TABLE treasury ADD CONSTRAINT treasury_code_check CHECK (code ~ '^[0-9]{3}$')",
            )
            weakened_check = exercise_check_loss(
                clean,
                expected,
                baseline,
                "ecb",
                "ecb_base_check",
                """ALTER TABLE ecb DROP CONSTRAINT ecb_base_check;
                   ALTER TABLE ecb ADD CONSTRAINT ecb_base_check CHECK (base IN ('EUR', 'USD'))""",
                INVALID_BASE,
                """ALTER TABLE ecb DROP CONSTRAINT ecb_base_check;
                   ALTER TABLE ecb ADD CONSTRAINT ecb_base_check CHECK (base = 'EUR')""",
            )
            # Keep all values intact. A CSV-only comparison cannot see a missing key.
            clean.sql("ALTER TABLE ecb DROP CONSTRAINT ecb_pkey")
            counts_without_key, value_changes = differences(clean, expected)
            if counts_without_key != baseline or value_changes:
                raise ValueError("dropping the key unexpectedly changed native record values")
            try:
                reconcile(clean, expected)
            except SchemaDrift as failure:
                schema_fault = str(failure)
                if schema_fault != "ecb: primary key differs":
                    raise
            else:
                raise ValueError("verification accepted the missing ECB composite key")
        return {
            "postgres": version,
            "source_stopped_before_restore": True,
            "rows_by_publisher": first,
            "retry_rows_by_publisher": second,
            "archive_bytes": archive.stat().st_size,
            "archive_sha256": digest,
            "pg_dump_seconds": round(dump_seconds, 6),
            "initial": initial,
            "retry": retry,
            "counts_after_deliberate_edits": counts_after_edits,
            "deliberate_edits_detected": changes,
            "schema_fault_preserved_all_values": True,
            "schema_fault_detected": schema_fault,
            "invalid_writes_rejected_by_constraint": rejected,
            "removed_check_detected": removed_check,
            "weakened_check_detected": weakened_check,
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
