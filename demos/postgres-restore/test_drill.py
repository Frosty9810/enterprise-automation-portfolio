"""Exercise the guards with actual PostgreSQL tools and fresh destination clusters."""

import hashlib
import json
import unittest

from drill import (
    Cluster,
    CommandFailure,
    backup,
    is_postgres_17,
    reconcile,
    restore,
    source_snapshot,
    user_relations,
    workspace,
)
from fetch_snapshot import DATA, verify_csv


class InputContractTests(unittest.TestCase):
    def test_version_uses_server_identity_before_vendor_suffix(self):
        for text, expected in [
            ("postgres (PostgreSQL) 17.12", True),
            ("postgres (PostgreSQL) 17.12 (Homebrew)", True),
            ("postgres (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)", True),
            ("postgres (PostgreSQL) 16.4 (vendor package 17.12)", False),
            ("pg_restore (PostgreSQL) 17.12", False),
            ("", False),
        ]:
            with self.subTest(version=text):
                self.assertEqual(is_postgres_17(text), expected)

    def test_source_verifier_rejects_wrong_months_with_unchanged_csv_and_total(self):
        data = (DATA / "events.csv").read_bytes()
        expected = json.loads((DATA / "EXPECTED.json").read_bytes())
        expected["month_counts"]["2025-01"] -= 1
        expected["month_counts"]["2025-02"] += 1
        with self.assertRaisesRegex(ValueError, "month"):
            verify_csv(data, expected)


class RestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = cls.enterClassContext(workspace())
        cls.data, _ = source_snapshot()
        cls.archive = cls.work / "good.dump"
        with Cluster(cls.work / "seed").running() as source:
            cls.digest, _ = backup(source, cls.data, cls.archive)

    def setUp(self):
        self.server = self.enterContext(Cluster(self.work / self._testMethodName).running())

    def test_truncated_archive_without_valid_receipt_is_refused(self):
        broken = self.work / "changed.dump"
        broken.write_bytes(self.archive.read_bytes()[: self.archive.stat().st_size // 2])
        with self.assertRaisesRegex(ValueError, "archive digest mismatch"):
            restore(self.server, broken, self.digest)
        self.assertEqual(user_relations(self.server), 0)

    def test_pg_restore_failure_rolls_back_all_relations(self):
        broken = self.work / "truncated.dump"
        raw = self.archive.read_bytes()[: self.archive.stat().st_size // 2]
        broken.write_bytes(raw)
        # Supply the truncated file's own digest to reach pg_restore itself.
        with self.assertRaisesRegex(CommandFailure, "pg_restore exited"):
            restore(self.server, broken, hashlib.sha256(raw).hexdigest())
        self.assertEqual(user_relations(self.server), 0)
        restore(self.server, self.archive, self.digest)
        reconcile(self.server, self.data)

    def test_full_comparison_locates_value_drift_even_with_same_count(self):
        restore(self.server, self.archive, self.digest)
        original = int(self.server.sql("SELECT count(*) FROM earthquakes"))
        key = (
            self.server.sql("""
            UPDATE earthquakes SET updated_ms = updated_ms + 1
            WHERE event_id = (SELECT min(event_id) FROM earthquakes) RETURNING event_id
        """)
            .decode()
            .strip()
        )
        self.assertEqual(int(self.server.sql("SELECT count(*) FROM earthquakes")), original)
        with self.assertRaisesRegex(ValueError, f"source mismatch at {key}: updated_ms"):
            reconcile(self.server, self.data)

    def test_reconciliation_rejects_missing_primary_key(self):
        restore(self.server, self.archive, self.digest)
        self.server.sql("ALTER TABLE earthquakes DROP CONSTRAINT earthquakes_pkey")
        with self.assertRaisesRegex(ValueError, "primary key"):
            reconcile(self.server, self.data)

    def test_restore_preserves_existing_destination_relation(self):
        self.server.sql("CREATE SCHEMA pgx; CREATE TABLE pgx.keep AS SELECT 7 AS value")
        with self.assertRaisesRegex(ValueError, "zero user relations"):
            restore(self.server, self.archive, self.digest)
        self.assertEqual(self.server.sql("SELECT value FROM pgx.keep").strip(), b"7")
        self.assertEqual(user_relations(self.server), 1)


if __name__ == "__main__":
    unittest.main()
