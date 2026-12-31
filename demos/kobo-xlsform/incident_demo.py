"""Generate a synthetic XLSForm and reconcile an offline Kobo JSON snapshot in SQLite."""

import argparse
import csv
import json
import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from uuid import UUID

FORM_ID = "synthetic_field_incident"
SCHEMA_VERSION = "2026122501"
CATEGORIES = {"access": "Access issue", "equipment": "Equipment issue", "other": "Other"}
FIELDS = ("incident_date", "category", "summary")
COLUMNS = ("_uuid", "schema_version", *FIELDS)


def build_form(path):
    import xlsxwriter

    sheets = {
        "survey": [
            ("type", "name", "label", "required", "calculation"),
            ("date", "incident_date", "When did the incident occur?", "yes"),
            ("select_one category", "category", "What kind of incident was it?", "yes"),
            (
                "text",
                "summary",
                "Describe the synthetic incident. Use invented details only.",
                "yes",
            ),
            ("calculate", "schema_version", "", "", f"'{SCHEMA_VERSION}'"),
        ],
        "choices": [
            ("list_name", "name", "label"),
            *(("category", name, label) for name, label in CATEGORIES.items()),
        ],
        "settings": [
            ("form_title", "form_id", "version"),
            ("Synthetic field incident", FORM_ID, SCHEMA_VERSION),
        ],
    }
    with xlsxwriter.Workbook(path) as book:
        for name, rows in sheets.items():
            sheet = book.add_worksheet(name)
            sheet.freeze_panes(1, 0)
            for index, row in enumerate(rows):
                sheet.write_row(index, 0, row)


def normalize(record):
    if not isinstance(record, dict):
        return None, "invalid_record"
    raw_uuid = record.get("_uuid")
    if not isinstance(raw_uuid, str) or not re.fullmatch(
        r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", raw_uuid
    ):
        return None, "invalid_uuid"
    if record.get("schema_version") != SCHEMA_VERSION:
        return None, "unsupported_schema_version"
    for name in FIELDS:
        value = record.get(name)
        if not isinstance(value, str) or not value.strip():
            return None, f"missing_or_invalid:{name}"
    incident_date = record["incident_date"]
    try:
        if date.fromisoformat(incident_date).isoformat() != incident_date:
            raise ValueError
    except ValueError:
        return None, "invalid_incident_date"
    if record["category"] not in CATEGORIES:
        return None, "invalid_category"
    return (str(UUID(raw_uuid)), SCHEMA_VERSION, *(record[name].strip() for name in FIELDS)), None


def reconcile(snapshot):
    if (
        not isinstance(snapshot, dict)
        or not isinstance(records := snapshot.get("results"), list)
        or type(snapshot.get("count")) is not int
        or snapshot["count"] != len(records)
        or "previous" not in snapshot
        or "next" not in snapshot
        or snapshot["previous"] is not None
        or snapshot["next"] is not None
    ):
        raise ValueError("expected a complete single-page Kobo JSON snapshot")

    audit = []
    accepted = []
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE candidates (row_no INTEGER PRIMARY KEY, uuid TEXT, payload TEXT)")
        for row_no, record in enumerate(records, start=1):
            row, reason = normalize(record)
            source_id = record.get("_id") if isinstance(record, dict) else None
            audit.append({"result_row": row_no, "_id": source_id, "outcome": reason})
            if row is not None:
                db.execute(
                    "INSERT INTO candidates VALUES (?, ?, ?)", (row_no, row[0], json.dumps(row))
                )

        # Group only valid records. An ambiguous UUID contributes no accepted record.
        for index, payload, first_row, variants in db.execute("""
            WITH groups AS (
                SELECT uuid, MIN(row_no) AS first_row, COUNT(DISTINCT payload) AS variants
                FROM candidates GROUP BY uuid
            )
            SELECT row_no, payload, first_row, variants
            FROM candidates JOIN groups USING (uuid) ORDER BY row_no
        """):
            if variants > 1:
                outcome = "conflicting_uuid"
            elif index != first_row:
                outcome = "duplicate_uuid"
            else:
                accepted.append(json.loads(payload))
                outcome = "accepted"
            audit[index - 1]["outcome"] = outcome
    return accepted, audit


def export(snapshot, output):
    accepted, audit = reconcile(snapshot)
    counts = dict.fromkeys(("accepted", "duplicate", "quarantined"), 0)
    for entry in audit:
        outcome = entry["outcome"]
        bucket = {"accepted": "accepted", "duplicate_uuid": "duplicate"}.get(outcome, "quarantined")
        counts[bucket] += 1
    report = {"received": len(audit), **counts, "results": audit}

    output.mkdir()
    with (output / "accepted.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for row in accepted:
            summary = row[-1]
            # The other columns are validated fixed values, canonical dates or UUIDs.
            if summary.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
                summary = "'" + summary
            writer.writerow([*row[:-1], summary])
    (output / "reconciliation.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build").add_argument("workbook", type=Path)
    ingest = commands.add_parser("ingest")
    ingest.add_argument("snapshot", type=Path)
    ingest.add_argument("output", type=Path, help="new directory for CSV and reconciliation report")
    args = parser.parse_args()
    try:
        if args.command == "build":
            build_form(args.workbook)
        else:
            counts = export(json.loads(args.snapshot.read_text(encoding="utf-8")), args.output)
            print(json.dumps(counts, sort_keys=True))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
