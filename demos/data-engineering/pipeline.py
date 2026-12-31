"""Validate one synthetic JSONL batch in Spark and update a local SQL star model."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

MODEL = Path(__file__).with_name("model.sql")
MAX_BYTES = 256 * 1024
MAX_EVENTS = 1_000
TEXT_FIELDS = ("source", "event_id", "account_id", "occurred_at", "event_type")
FIELDS = (*TEXT_FIELDS, "amount_cents")


def _unique_keys(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"duplicate JSON key: {key}")
        record[key] = value
    return record


def _read_batch(batch: Path) -> list[tuple]:
    # Validate the JSON boundary before Spark to prevent implicit type coercion.
    with batch.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"batch exceeds {MAX_BYTES} bytes")
    lines = raw.splitlines()
    if not 1 <= len(lines) <= MAX_EVENTS:
        raise ValueError(f"batch must contain 1 to {MAX_EVENTS} events")

    rows = []
    for line_no, line in enumerate(lines, 1):
        try:
            record = json.loads(line.decode("utf-8"), object_pairs_hook=_unique_keys)
            if not isinstance(record, dict) or record.keys() != set(FIELDS):
                raise ValueError("expected exactly " + ", ".join(FIELDS))
            if any(not isinstance(record[field], str) for field in TEXT_FIELDS):
                raise ValueError("expected string event fields")
            # JSON escapes can represent lone surrogates even in UTF-8 input.
            for field in TEXT_FIELDS:
                record[field].encode("utf-8")
            amount = record["amount_cents"]
            if amount is not None and (type(amount) is not int or not 0 <= amount <= 10**9):
                raise ValueError("amount_cents must be null or an integer from 0 to 1000000000")
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"{batch.name}:{line_no}: {exc}") from exc
        rows.append((line_no, *(record[field] for field in FIELDS)))
    return rows


@contextmanager
def spark_session():
    from pyspark.sql import SparkSession

    # Spark captures the worker interpreter at startup. Match this process
    # even when the caller uses a virtual environment without activating it.
    uses_default_python = "PYSPARK_PYTHON" not in os.environ
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    try:
        spark = (
            SparkSession.builder.master("local[2]")
            .appName("portfolio-data-engineering")
            .config("spark.driver.host", "127.0.0.1")
            .config("spark.driver.bindAddress", "127.0.0.1")
            .config("spark.sql.session.timeZone", "UTC")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
    finally:
        if uses_default_python:
            os.environ.pop("PYSPARK_PYTHON", None)

    try:
        yield spark
    finally:
        spark.stop()


def _normalize(rows, spark):
    from pyspark.sql import functions as F

    staged = spark.createDataFrame(
        rows,
        "line_no INT, source STRING, event_id STRING, account_id STRING, "
        "occurred_at STRING, event_type STRING, amount_cents LONG",
    )
    ts = F.try_to_timestamp("occurred_at", F.lit("yyyy-MM-dd'T'HH:mm:ssX"))
    ids_ok = F.col("event_id").rlike(r"\A[A-Za-z0-9._-]{1,64}\z") & F.col("account_id").rlike(
        r"\A[A-Za-z0-9._-]{1,64}\z"
    )
    timestamp_ok = (
        F.col("occurred_at").rlike(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\z")
        & ts.isNotNull()
        & (F.substring("occurred_at", 1, 4) != "0000")
    )
    billing = (
        (F.col("source") == "billing")
        & (F.col("event_type") == "invoice_paid")
        & F.col("amount_cents").isNotNull()
    )
    crm = (
        (F.col("source") == "crm")
        & F.col("event_type").isin("lead_created", "lead_qualified")
        & F.col("amount_cents").isNull()
    )
    return staged.select(
        "line_no",
        "source",
        "event_id",
        F.substring("occurred_at", 1, 10).alias("event_date"),
        "account_id",
        "occurred_at",
        "event_type",
        "amount_cents",
        (ids_ok & timestamp_ok & (billing | crm)).alias("valid"),
    ).collect()


def load_batch(
    batch: Path, warehouse: Path, *, spark: SparkSession | None = None
) -> dict[str, int]:
    """Insert new events atomically; exact replays are counted without modifying facts."""
    rows = _read_batch(batch)
    if spark is None:
        with spark_session() as local:
            normalized = _normalize(rows, local)
    else:
        normalized = _normalize(rows, spark)

    invalid = [event.line_no for event in normalized if not event.valid]
    if invalid:
        raise ValueError(
            f"{batch.name}:{min(invalid)}: invalid identifier, UTC timestamp, or event fields"
        )

    warehouse.parent.mkdir(parents=True, exist_ok=True)
    counts = {"inserted": 0, "replayed": 0}
    with closing(sqlite3.connect(warehouse)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("BEGIN IMMEDIATE;\n" + MODEL.read_text(encoding="utf-8"))
        for event in normalized:
            _, source, event_id, *payload, _ = event
            existing = db.execute(
                "SELECT event_date, account_id, occurred_at, event_type, amount_cents "
                "FROM fact_event WHERE source = ? AND event_id = ?",
                (source, event_id),
            ).fetchone()
            if existing is not None:
                if existing != tuple(payload):
                    raise ValueError(f"conflicting event: {source}/{event_id}")
                counts["replayed"] += 1
                continue
            db.execute("INSERT OR IGNORE INTO dim_date VALUES (?)", (event.event_date,))
            db.execute("INSERT OR IGNORE INTO dim_account VALUES (?)", (event.account_id,))
            db.execute(
                "INSERT INTO fact_event "
                "(source, event_id, event_date, account_id, occurred_at, event_type, amount_cents) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (source, event_id, *payload),
            )
            counts["inserted"] += 1
    return counts


def export_bi(warehouse: Path, destination: Path) -> None:
    """Write a consistent SQL snapshot to CSV, replacing the old export atomically."""
    if warehouse.resolve() == destination.resolve():
        raise ValueError("warehouse and CSV destination must be different")
    temporary = None
    try:
        read_only = warehouse.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(read_only, uri=True)) as db:
            result = db.execute(
                "SELECT event_date, account_id, paid_invoice_count, paid_amount_cents, "
                "leads_created, leads_qualified FROM bi_daily_account "
                "ORDER BY event_date, account_id"
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", dir=destination.parent, delete=False
            ) as output:
                temporary = Path(output.name)
                writer = csv.writer(output, lineterminator="\n")
                writer.writerow(column[0] for column in result.description)
                writer.writerows(result)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("warehouse", type=Path)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    if len({path.resolve() for path in (args.batch, args.warehouse, args.csv)}) != 3:
        parser.error("batch, warehouse, and CSV paths must be distinct")
    print(json.dumps(load_batch(args.batch, args.warehouse)))
    export_bi(args.warehouse, args.csv)


if __name__ == "__main__":
    main()
