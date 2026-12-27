import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("recovery.py")
C = "coordinator.db"
D = "destination.db"


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.op = "first"
        self.cli("init")

    def cli(self, action, *values, code=0, crash="", path=D, decision_id="fixture-decision"):
        identity = [] if action == "init" else ["tenant", "provider", self.op]
        decision = (
            ["--decision-id", decision_id]
            if action in {"approve", "cancel", "dispatch", "replay"} and decision_id is not None
            else []
        )
        process = subprocess.run(
            [
                sys.executable,
                SCRIPT,
                "--destination",
                path,
                action,
                *identity,
                *map(str, values),
                *decision,
            ],
            cwd=self.root,
            env=dict(os.environ, RECOVERY_TEST_EXIT=crash),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(process.returncode, 77 if crash else code, process)
        if process.stdout:
            return json.loads(process.stdout)

    def sql(self, file, query, *values):
        target = self.root / file
        self.assertTrue(target.exists())
        with closing(sqlite3.connect(target)) as db, db:
            db.execute("PRAGMA foreign_keys=OFF")  # permit deliberately broken fixtures
            return db.execute(query, values).fetchall()

    def check(self, state, version, attempts, effects):
        self.assertEqual(
            self.sql(C, "SELECT state,state_version,attempts FROM operations"),
            [(state, version, attempts)],
        )
        for table in ("effects", "receipts"):
            self.assertEqual(self.sql(D, f"SELECT count(*) FROM {table}"), [(effects,)])
        self.assertEqual(
            self.sql(C, "SELECT count(*) FROM audit WHERE reason='reserved'"), [(attempts,)]
        )

    def prepare(self, value="blue"):
        self.digest = self.cli("propose", "v1", value)["digest"]
        self.cli("approve", 1, self.digest)

    def test_boundaries(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="before_dispatch")
        self.check("approved", 2, 0, 0)
        self.cli("dispatch", 2, self.digest, crash="after_reservation", decision_id="first-send")
        self.check("dispatching", 3, 1, 0)
        for version, digest in [(2, self.digest), (4, self.digest), (3, "bad")]:
            self.cli("replay", version, digest, code=1)
            self.check("dispatching", 3, 1, 0)
        self.cli("cancel", 3, self.digest, code=1)
        self.cli("replay", 3, self.digest, code=1)
        self.check("uncertain", 4, 1, 0)
        self.cli("cancel", 4, self.digest, code=1)
        self.cli("replay", 4, self.digest, crash="after_commit", decision_id="recovery-send")
        self.check("dispatching", 5, 2, 1)
        self.cli("reconcile")
        self.check("committed", 6, 2, 1)
        self.assertEqual(
            self.sql(C, "SELECT decision_id FROM audit WHERE reason='reserved' ORDER BY seq"),
            [("first-send",), ("recovery-send",)],
        )
        self.assertEqual(
            self.sql(C, "SELECT reason FROM audit ORDER BY seq DESC LIMIT 1"),
            [("reconciled_commit",)],
        )
        self.cli("cancel", 6, self.digest, code=1)
        self.cli("replay", 6, self.digest, code=1)
        self.check("committed", 6, 2, 1)

    def test_ack(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="after_ack")
        before = self.sql(C, "SELECT * FROM operations")
        self.cli("inspect")
        self.cli("propose", "v1", "changed", code=1)
        self.assertEqual(self.sql(C, "SELECT * FROM operations"), before)
        self.check("committed", 4, 1, 1)
        self.assertEqual(
            [e["reason"] for e in self.cli("inspect")["audit"][-2:]],
            ["acknowledged_commit", "identity_conflict"],
        )
        request = '{"label":"blue","operation_id":"first","provider":"provider","tenant":"tenant","version":1}'
        key = '["tenant","provider","first"]'
        self.assertEqual(
            self.sql(D, "SELECT * FROM receipts"),
            [(key, request, hashlib.sha256(request.encode()).hexdigest())],
        )
        self.assertEqual(self.sql(D, "SELECT * FROM effects"), [(key, '{"label":"blue"}')])

    def test_decisions(self):
        self.cli("propose", "v2", "blue", code=2)
        self.cli("propose", "v1", "bad label", code=2)
        self.prepare()
        before = self.sql(C, "SELECT * FROM operations")
        self.cli("dispatch", 1, self.digest, code=1)
        self.cli("dispatch", 2, "0" * 64, code=1)
        self.cli("propose", "v1", "red", code=1)
        self.assertEqual(before, self.sql(C, "SELECT * FROM operations"))
        self.assertEqual(
            self.sql(C, "SELECT reason FROM audit ORDER BY seq")[-3:],
            [("stale_version",), ("digest_mismatch",), ("identity_conflict",)],
        )
        self.cli("cancel", 2, self.digest)
        self.cli("dispatch", 3, self.digest, code=1)
        self.check("cancelled", 3, 0, 0)

    def test_competing_decision_ids(self):
        digest = self.cli("propose", "v1", "blue")["digest"]
        self.cli("approve", 1, digest, decision_id=None, code=2)
        self.cli("approve", 1, digest, decision_id="invalid label", code=2)
        self.cli("approve", 1, digest, decision_id="accepted")
        self.cli("approve", 1, digest, decision_id="stale", code=1)
        self.cli("dispatch", 2, "bad", decision_id="wrong-digest", code=1)
        # Reusing the accepted label still evaluates the guards and logs a new event.
        self.cli("approve", 1, digest, decision_id="accepted", code=1)
        self.check("approved", 2, 0, 0)
        expected = [
            ("approved", 2, "accepted"),
            ("stale_version", 2, "stale"),
            ("digest_mismatch", 2, "wrong-digest"),
            ("stale_version", 2, "accepted"),
        ]
        self.assertEqual(
            self.sql(
                C,
                """SELECT reason,state_version,decision_id FROM audit
                WHERE decision_id IS NOT NULL ORDER BY seq""",
            ),
            expected,
        )
        audit = self.cli("inspect")["audit"]
        self.assertIsNone(audit[0]["decision_id"])
        self.assertEqual(
            [(e["reason"], e["state_version"], e["decision_id"]) for e in audit[1:]], expected
        )

    def test_legacy_audit_migration(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="after_commit")
        self.sql(C, "ALTER TABLE audit DROP COLUMN decision_id")
        legacy = self.sql(C, "SELECT * FROM audit ORDER BY seq")
        operation = self.sql(C, "SELECT * FROM operations")
        original_destination = (self.root / D).read_bytes()
        for _ in range(2):
            inspection = self.cli("inspect")
            self.assertEqual([e["decision_id"] for e in inspection["audit"]], [None] * len(legacy))
            self.assertEqual(
                self.sql(C, "SELECT * FROM audit ORDER BY seq"), [(*row, None) for row in legacy]
            )
            self.assertEqual(self.sql(C, "SELECT * FROM operations"), operation)
        self.check("dispatching", 3, 1, 1)
        self.assertEqual(self.cli("reconcile")["reason"], "reconciled_commit")
        self.assertEqual((self.root / D).read_bytes(), original_destination)
        self.check("committed", 4, 1, 1)

    def test_repeated_reconcile_preserves_uncertain_version(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="after_reservation")
        self.check("dispatching", 3, 1, 0)
        for _ in range(2):
            result = self.cli("reconcile")
            self.assertEqual((result["reason"], result["state_version"]), ("absent", 4))
            self.check("uncertain", 4, 1, 0)
        self.assertEqual(
            self.sql(
                C,
                """SELECT reason,state,state_version,attempts,decision_id FROM audit
                WHERE action='reconcile' ORDER BY seq""",
            ),
            [("absent", "uncertain", 4, 1, None)] * 2,
        )

    def test_refusal(self):
        self.prepare("REFUSE")
        self.cli("dispatch", 2, self.digest)
        self.cli("cancel", 4, self.digest, code=1)
        self.check("rejected", 4, 1, 0)

    def test_exhaustion(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="after_reservation")
        for version in (4, 6):
            self.cli("reconcile")
            self.cli("replay", version, self.digest, crash="after_reservation")
        self.cli("reconcile")
        self.assertEqual(self.cli("replay", 8, self.digest, code=1)["reason"], "budget_exhausted")
        self.check("uncertain", 8, 3, 0)
        key, request, digest = self.sql(C, "SELECT id,request,digest FROM operations")[0]
        self.sql(D, "INSERT INTO receipts VALUES(?,?,?)", key, request, digest)
        self.sql(D, "INSERT INTO effects VALUES(?,?)", key, '{"label":"blue"}')
        self.cli("reconcile")
        self.check("committed", 9, 3, 1)

    def test_damage(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="after_commit")
        original = (self.root / D).read_bytes()
        for fault in (
            "DELETE FROM effects",
            "DELETE FROM receipts",
            "UPDATE receipts SET digest='other'",
            "UPDATE receipts SET request='other'",
            "UPDATE receipts SET id='other'",
            "UPDATE effects SET id='other'",
            "UPDATE effects SET payload='other'",
        ):
            with self.subTest(fault=fault):
                (self.root / D).write_bytes(original)
                self.sql(D, fault)
                damaged = (self.root / D).read_bytes()
                self.assertEqual(self.cli("reconcile")["reason"], "inconsistent")
                self.cli("replay", 4, self.digest, code=1)
                self.assertEqual((self.root / D).read_bytes(), damaged)
                self.assertEqual(
                    self.sql(C, "SELECT state,state_version,attempts FROM operations"),
                    [("uncertain", 4, 1)],
                )

    def test_binding(self):
        self.prepare()
        self.cli("dispatch", 2, self.digest, crash="after_commit")
        saved = self.root / "saved.db"
        (self.root / D).rename(saved)
        self.cli("reconcile")
        self.cli("replay", 4, self.digest, code=1)
        self.assertFalse((self.root / D).exists())
        alternate = self.root / "alternate.db"
        alternate.write_bytes(saved.read_bytes())
        self.sql(alternate, "DELETE FROM effects")
        self.sql(alternate, "DELETE FROM receipts")
        self.cli("replay", 4, self.digest, path=alternate, code=1)
        self.sql(alternate, "UPDATE destination SET instance=?", "0" * 32)
        alternate.rename(self.root / D)
        self.assertEqual(self.cli("reconcile")["reason"], "wrong_instance")
        self.cli("replay", 4, self.digest, code=1)
        self.check("uncertain", 4, 1, 0)
        saved.replace(self.root / D)
        self.cli("replay", 4, self.digest)
        self.check("committed", 5, 1, 1)

    def test_late_audit(self):
        self.prepare()
        self.sql(
            C,
            """CREATE TRIGGER fail BEFORE INSERT ON audit WHEN NEW.reason='acknowledged_commit'
            BEGIN SELECT RAISE(ABORT,'late failure'); END""",
        )
        self.cli("dispatch", 2, self.digest, code=2)
        self.check("dispatching", 3, 1, 1)
        self.cli("reconcile")
        self.check("committed", 4, 1, 1)

    def test_destination_rollback(self):
        self.prepare()
        self.sql(
            D,
            """CREATE TRIGGER fail BEFORE INSERT ON effects
            BEGIN SELECT RAISE(IGNORE); END""",
        )
        self.assertEqual(self.cli("dispatch", 2, self.digest)["reason"], "unavailable")
        self.check("uncertain", 4, 1, 0)

    def test_distinct_operations(self):
        for self.op in ("first", "second"):
            self.prepare()
            self.cli("dispatch", 2, self.digest)
        self.assertEqual(
            self.sql(D, "SELECT count(*),count(DISTINCT payload) FROM effects"), [(2, 1)]
        )

    def test_early_cancel(self):
        digest = self.cli("propose", "v1", "blue")["digest"]
        self.cli("cancel", 1, digest, decision_id="withdraw")
        self.cli("approve", 2, digest, code=1)
        self.assertEqual(
            self.sql(C, "SELECT decision_id FROM audit WHERE reason='cancelled'"),
            [("withdraw",)],
        )
        self.check("cancelled", 2, 0, 0)

    def test_reservation_rollback(self):
        self.prepare()
        self.sql(
            C,
            """CREATE TRIGGER fail BEFORE INSERT ON audit WHEN NEW.reason='reserved'
            BEGIN SELECT RAISE(ABORT,'reservation failure'); END""",
        )
        self.cli("dispatch", 2, self.digest, code=2)
        self.check("approved", 2, 0, 0)
