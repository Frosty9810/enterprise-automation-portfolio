"""Regression checks for XLSForm compilation and SQLite reconciliation."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from incident_demo import build_form, export, reconcile

FIXTURE = Path(__file__).with_name("fixtures") / "submissions.json"


class FormChecks(unittest.TestCase):
    def test_reproducible_workbook_and_compiled_form_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            xlsx = Path(directory) / "incident.xlsx"
            second = Path(directory) / "repeat.xlsx"
            xml = Path(directory) / "incident.xml"
            build_form(xlsx)
            build_form(second)
            self.assertEqual(xlsx.read_bytes(), second.read_bytes())
            subprocess.run(
                [sys.executable, "-m", "pyxform.xls2xform", xlsx, xml, "--skip_validate"],
                check=True,
                capture_output=True,
            )
            tree = ElementTree.parse(xml)

        ns = {"xf": "http://www.w3.org/2002/xforms"}
        instance = tree.find(".//xf:model/xf:instance/xf:data", ns)
        self.assertEqual(
            instance.attrib, {"id": "synthetic_field_incident", "version": "2026122501"}
        )
        bindings = {b.get("nodeset"): b for b in tree.findall(".//xf:bind", ns)}
        for field in ("incident_date", "category", "summary"):
            self.assertEqual(bindings[f"/data/{field}"].get("required"), "true()")
        self.assertEqual(bindings["/data/incident_date"].get("type"), "date")
        self.assertEqual(bindings["/data/schema_version"].get("calculate"), "'2026122501'")
        names = tree.findall(".//xf:instance[@id='category']//xf:name", ns)
        self.assertEqual([name.text for name in names], ["access", "equipment", "other"])
        self.assertIn("/data/meta/instanceID", bindings)


class ReconciliationChecks(unittest.TestCase):
    def setUp(self):
        self.snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_fixture_acceptance_report_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "export"
            export(self.snapshot, output)
            report = json.loads((output / "reconciliation.json").read_text(encoding="utf-8"))
            with (output / "accepted.csv").open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(
                    reader.fieldnames,
                    ["_uuid", "schema_version", "incident_date", "category", "summary"],
                )
                accepted = list(reader)

        self.assertEqual(
            [report[key] for key in ("received", "accepted", "duplicate", "quarantined")],
            [7, 2, 1, 4],
        )
        self.assertEqual(
            [(row["result_row"], row["_id"], row["outcome"]) for row in report["results"]],
            [
                (1, 101, "accepted"),
                (2, 102, "duplicate_uuid"),
                (3, 103, "unsupported_schema_version"),
                (4, 104, "missing_or_invalid:category"),
                (5, 105, "accepted"),
                (6, 106, "conflicting_uuid"),
                (7, 107, "conflicting_uuid"),
            ],
        )
        self.assertEqual(
            [row["_uuid"] for row in accepted],
            [
                "11111111-2222-4333-8444-000000000001",
                "11111111-2222-4333-8444-000000000004",
            ],
        )
        self.assertEqual(accepted[0]["summary"], "Practice kit latch was loose, kit set aside.")
        self.assertEqual(accepted[1]["category"], "access")

    def test_reversing_input_cannot_promote_either_conflicting_record(self):
        forward, _ = reconcile(self.snapshot)
        self.snapshot["results"].reverse()
        reverse, audit = reconcile(self.snapshot)
        self.assertEqual(sorted(forward), sorted(reverse))
        self.assertEqual(
            {row["_id"] for row in audit if row["outcome"] == "conflicting_uuid"}, {106, 107}
        )

    def test_invalid_record_does_not_block_later_valid_row_for_uuid(self):
        row = self.snapshot["results"][0]
        self.snapshot.update(count=2, results=[row | {"summary": " "}, row])
        accepted, audit = reconcile(self.snapshot)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(
            [row["outcome"] for row in audit], ["missing_or_invalid:summary", "accepted"]
        )

    def test_invalid_field_values_are_quarantined_before_export(self):
        row = self.snapshot["results"][0]
        self.snapshot.update(
            count=3,
            results=[
                row | {"_uuid": "broken"},
                row | {"incident_date": "2026-02-29"},
                row | {"category": "unlisted"},
            ],
        )
        accepted, audit = reconcile(self.snapshot)
        self.assertFalse(accepted)
        self.assertEqual(
            [row["outcome"] for row in audit],
            ["invalid_uuid", "invalid_incident_date", "invalid_category"],
        )

    def test_incomplete_snapshot_creates_no_export(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "export"
            for changes in ({"count": 10}, {"next": "https://example.invalid/page/2"}):
                with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "complete"):
                    export(self.snapshot | changes, output)
                self.assertFalse(output.exists())

    def test_csv_neutralizes_a_formula_like_summary(self):
        row = self.snapshot["results"][0] | {"summary": "  =1+2"}
        self.snapshot.update(count=1, results=[row])
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "export"
            export(self.snapshot, output)
            with (output / "accepted.csv").open(encoding="utf-8", newline="") as stream:
                self.assertEqual(next(csv.DictReader(stream))["summary"], "'=1+2")


if __name__ == "__main__":
    unittest.main()
