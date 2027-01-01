"""Prospective controls using only locally invented station records.

Check the corresponding source invariant in the public release. Each indexed
observation should join to one captured file with the same observation timestamp.

>>> query("frozen/release.json",
...       "SELECT count(*), count(source.key), "
...       "sum((row.value ->> '$.observation_utc') = (source.value ->> '$.observed_utc')) "
...       "FROM json_each(?1, '$.index') AS row LEFT JOIN json_each(?1, '$.native_sources') "
...       "AS source ON source.key = (row.value ->> '$.source')")
[(11, 11, 11)]
"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from . import engine
except ImportError:  # Direct test discovery from this directory.
    import engine


class FieldReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.native = self.root / "native"
        self.native.mkdir()
        self.source = self.native / "test-station.json"
        self.timestamp = "2030-09-01T12:00:00Z"
        body = {
            "metadata": {"id": "9870001", "name": "Synthetic Wharf"},
            "data": [
                {"year": "2030", "month": "6", "MHW": "1.225", "MLW": "0.491", "LWI": ""},
                {"year": "2030", "month": "7", "MHW": "1.374", "MLW": "0.601", "LWI": ""},
            ],
        }
        self.source.write_bytes(json.dumps(body).encode())
        native_bytes = self.source.read_bytes()
        self.entry = {
            "id": "fixture.june",
            "publisher": "noaa",
            "source": self.source.name,
            "locator": "/data/0",
            "identity": {"station_id": "9870001", "year_month": "2030-06"},
            "observation_utc": self.timestamp,
            "grain": "station-month",
            "product": "monthly_mean",
            "datum": "STND",
            "query_units": "metric",
            "height_unit": "m",
        }
        self.release = {
            "release_id": "fixture-1",
            "index": [self.entry],
            "native_sources": {
                self.source.name: {
                    "url": "https://example.invalid/obs?station=9870001&datum=STND&units=metric&product=monthly_mean",
                    "observed_utc": self.timestamp,
                    "bytes": len(native_bytes),
                    "sha256": hashlib.sha256(native_bytes).hexdigest(),
                }
            },
        }
        self.release_path = self.root / "release.json"
        self.pin = self.pin_fixture()
        self.request = {
            "publisher": "noaa",
            "operator": {
                "requested_field": "MHW",
                "requested_unit": "m",
                "context": {"station_id": "9870001", "year_month": "2030-06", "datum": "STND"},
            },
        }

    def pin_fixture(self):
        raw = json.dumps(self.release).encode()
        self.release_path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def run_request(self):
        return engine.review_request(
            self.request, self.release_path, expected_release_sha256=self.pin
        )

    def assert_review(self):
        result = self.run_request()
        self.assertEqual(result["status"], "review")
        self.assertIsNone(result["value"])
        self.assertIsNone(result["native_pointer"])
        self.assertIsNone(result["provenance"])

    def test_scoped_native_field_and_citation(self):
        result = self.run_request()
        self.assertEqual(result["status"], "proposal_pending_review")
        self.assertEqual(
            (result["value"], result["unit"], result["native_pointer"]),
            ("1.225", "m", "/data/0/MHW"),
        )
        citation = result["provenance"]
        self.assertEqual(citation["release_sha256"], self.pin)
        self.assertEqual(
            citation["sha256"], self.release["native_sources"][self.source.name]["sha256"]
        )
        self.assertEqual(citation["record_id"], "fixture.june")
        self.assertEqual(citation["identity"], self.entry["identity"])
        self.assertEqual((citation["datum"], citation["product"]), ("STND", "monthly_mean"))

    def test_swapping_field_changes_value_and_pointer(self):
        self.request["operator"]["requested_field"] = "MLW"
        result = self.run_request()
        self.assertEqual(
            (result["field"], result["value"], result["native_pointer"]),
            ("MLW", "0.491", "/data/0/MLW"),
        )
        self.request["operator"]["requested_field"] = "LWI"
        self.assert_review()

    def test_swapped_native_fields_under_pinned_digest(self):
        self.assertEqual(self.run_request()["value"], "1.225")
        body = json.loads(self.source.read_bytes())
        row = body["data"][0]
        row["MHW"], row["MLW"] = row["MLW"], row["MHW"]
        self.source.write_bytes(json.dumps(body).encode())
        self.assertEqual(
            self.source.stat().st_size, self.release["native_sources"][self.source.name]["bytes"]
        )
        self.assert_review()

    def test_wrong_date_present_in_native_bytes_but_withheld_from_index(self):
        self.request["operator"]["context"]["year_month"] = "2030-07"
        self.assert_review()

    def test_wrong_date_at_selected_native_pointer(self):
        self.entry["locator"] = "/data/1"
        self.pin = self.pin_fixture()
        self.assert_review()

    def test_withheld_source(self):
        self.source.unlink()
        self.assert_review()

    def test_native_bytes_changed(self):
        self.source.write_bytes(self.source.read_bytes().replace(b"1.225", b"9.111"))
        self.assert_review()

    def test_release_changed(self):
        self.release_path.write_bytes(self.release_path.read_bytes() + b" ")
        self.assert_review()

    def test_scope_and_unit_mismatch(self):
        for context, unit in [({"datum": "MLLW"}, "m"), ({"fiscal_year": 2030}, "m"), ({}, "feet")]:
            with self.subTest(context=context, unit=unit):
                self.request["operator"]["context"] = {**self.entry["identity"], **context}
                self.request["operator"]["requested_unit"] = unit
                self.assert_review()

    def test_dimensions_and_field_operators_are_significant(self):
        # Pre-freeze synthetic regression: m², m³, MHW² and MHW% all incorrectly proposed MHW in metres.
        for selector, unit in [
            ("MHW", "m²"),
            ("MHW", "m³"),
            ("MHW", "m/s"),
            ("MHW²", "m"),
            ("MHW%", "m"),
            ("M/HW", "m"),
            ("M.HW", "m"),
        ]:
            with self.subTest(selector=selector, unit=unit):
                self.request["operator"].update(requested_field=selector, requested_unit=unit)
                self.assert_review()
        self.request["operator"].update(requested_field="MHW", requested_unit="metre")
        self.assertEqual(self.run_request()["unit"], "m")

    def test_ambiguous_station_only_request(self):
        july = {
            **self.entry,
            "id": "fixture.july",
            "locator": "/data/1",
            "identity": {"station_id": "9870001", "year_month": "2030-07"},
        }
        self.release["index"].append(july)
        self.pin = self.pin_fixture()
        del self.request["operator"]["context"]["year_month"]
        self.assert_review()
        self.assertEqual(self.run_request()["eligible_records"], ["fixture.june", "fixture.july"])

    def directory_fixture(self, publisher, filename, raw, locator, identity):
        source = self.native / filename
        source.write_bytes(raw)
        self.release["native_sources"] = {
            filename: {
                "url": "https://example.invalid/" + filename,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "observed_utc": self.timestamp,
            }
        }
        self.release["index"] = [
            {
                "id": "fixture.directory",
                "publisher": publisher,
                "source": filename,
                "locator": locator,
                "identity": identity,
                "observation_utc": self.timestamp,
                "grain": "directory",
            }
        ]
        self.pin = self.pin_fixture()
        self.request = {
            "publisher": publisher,
            "operator": {"requested_unit": None, "context": identity},
        }

    def test_census_preserves_identifiers_and_restricts_geographic_grain(self):
        self.directory_fixture(
            "census",
            "states.txt",
            b"STATE|STUSAB|STATE_NAME|STATENS\n03|XX|Sample|00060123\n",
            "STATE=03",
            {"state_fips": "03"},
        )
        self.request["operator"]["requested_field"] = "STATENS"
        result = self.run_request()
        self.assertEqual(
            (result["value"], result["native_pointer"]), ("00060123", "STATE=03/STATENS")
        )
        self.request["operator"]["context"] = {"geography_grain": "county", "state_fips": "03"}
        self.assert_review()

    def test_economy_nested_code_label_and_historical_scope(self):
        row = {
            "id": "XQZ",
            "region": {"id": "REG", "value": "Test Region"},
            "incomeLevel": {"id": "INC"},
        }
        self.directory_fixture(
            "worldbank",
            "economy.json",
            json.dumps([{}, [row]]).encode(),
            "/1/0",
            {"economy_id": "XQZ"},
        )
        op = self.request["operator"]
        op["requested_field"] = "region.id"
        self.assertEqual(self.run_request()["native_pointer"], "/1/0/region/id")
        op.update(requested_field="region", requested_unit="label")
        self.assertEqual(self.run_request()["value"], "Test Region")
        op["context"] = {"economy_id": "XQZ", "as_of_year": 2029}
        self.assert_review()

    def test_cli_reads_stdin_and_enforces_public_pin(self):
        command = [sys.executable, str(Path(engine.__file__))]
        run = subprocess.run(
            command + ["--release", str(self.release_path)],
            input=json.dumps(self.request),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(json.loads(run.stdout)["reason"], "Unrecognized release digest")
        help_text = subprocess.check_output(command + ["--help"], text=True)
        self.assertIn("requested_field", help_text)


if __name__ == "__main__":
    unittest.main()
