"""Exercise the guards with actual PostgreSQL tools and fresh destination clusters."""

import hashlib
import unittest

from drill import (
    Cluster,
    CommandFailure,
    backup,
    reconcile,
    restore,
    source_snapshot,
    user_relations,
    workspace,
)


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
