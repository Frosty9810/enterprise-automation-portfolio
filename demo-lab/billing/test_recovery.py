import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from recovery import HERE, REVIEWER, Decision, Ledger, Signal


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "procedures.json"
        self.refs = json.loads((HERE / "procedures.json").read_text())
        self.source.write_text(json.dumps(self.refs))
        self.restart()
        self.event = Signal.model_validate_json((HERE / "event.json").read_text())

    def restart(self):
        self.store = Ledger(self.folder, self.source)
        self.addCleanup(self.store.db.close)

    def prepare(self, **opts):
        row = self.store.intake(self.event)
        return Decision(
            event=self.event.id, digest=row["digest"], reviewer=REVIEWER, action="approve", **opts
        )

    def test_replay(self):
        d = self.prepare()
        self.assertEqual(self.store.intake(self.event)["deliveries"], 2)
        self.event.data.object.amount_remaining += 1
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.store.intake(self.event)
        for _ in range(2):
            self.assertEqual(self.store.decide(d)["receipt"]["localEffects"], 1)

    def test_denial(self):
        d = self.prepare()
        with self.assertRaises(ValueError):
            Decision(**(d.model_dump() | {"reviewer": "analyst"}))
        with self.assertRaises(ValueError):
            self.store.decide(d.model_copy(update={"digest": "wrong"}))
        self.store.decide(d.model_copy(update={"action": "deny"}))
        with self.assertRaises(ValueError):
            self.store.decide(d)
        self.assertEqual(self.store.case(d.event)["receipt"]["localEffects"], 0)

    def test_record_change(self):
        d = self.prepare()
        self.store.call("change", self.store.case(d.event)["receipt"]["receiptId"])
        with self.assertRaisesRegex(ValueError, "RevenueOS"):
            self.store.decide(d)

    def test_changed_procedure(self):
        d = self.prepare()
        self.refs[0]["revision"] += 1
        self.source.write_text(json.dumps(self.refs))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.store.decide(d)

    def test_missing(self):
        self.source.write_text("[]")
        with self.assertRaisesRegex(ValueError, "Escalation"):
            self.store.decide(self.prepare())

    def test_conflict(self):
        self.refs.append(self.refs[0] | {"instruction": "Hold"})
        self.source.write_text(json.dumps(self.refs))
        with self.assertRaisesRegex(ValueError, "Escalation"):
            self.store.decide(self.prepare())

    def test_restart(self):
        d = self.prepare(outcome="timeout_after")
        call = self.store.call

        def crash(*args):
            result = call(*args)
            if args[0] == "inspect":
                return result
            raise TimeoutError()

        with patch.object(self.store, "call", crash), self.assertRaises(TimeoutError):
            self.store.decide(d)
        self.store.db.close()
        self.restart()
        self.refs[0]["revision"] += 1
        self.source.write_text(json.dumps(self.refs))
        self.assertEqual(self.store.decide(d)["status"], "uncertain")
        for _ in range(2):
            row = self.store.decide(d.model_copy(update={"action": "reconcile"}))
            self.assertEqual(
                (row["status"], row["receipt"]["attempts"], row["receipt"]["localEffects"]),
                ("completed", 1, 1),
            )

    def test_interrupted_before_write(self):
        d = self.prepare()
        with (
            patch.object(self.store, "call", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
        ):
            self.store.decide(d)
        self.refs[0]["revision"] += 1
        self.source.write_text(json.dumps(self.refs))
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.store.decide(d)
        with self.assertRaisesRegex(ValueError, "RevenueOS"):
            self.store.decide(d.model_copy(update={"action": "reconcile"}))
        intent = self.store.case(d.event)["receipt"]["receiptId"]
        self.assertEqual(self.store.call("inspect", intent)["localEffects"], 0)
