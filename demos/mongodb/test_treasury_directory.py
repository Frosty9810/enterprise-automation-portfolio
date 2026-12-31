"""Exercise the public Treasury CLI against isolated databases on a real MongoDB server."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import treasury_directory as treasury
from bson.code import Code
from ledger import local_client

CLI = Path(__file__).resolve().with_name("treasury_directory.py")


class TreasuryAcceptance(unittest.TestCase):
    def setUp(self):
        self.client = local_client()
        self.addCleanup(self.client.close)
        self.db = self.client[f"treasury_test_{uuid4().hex}"]
        self.addCleanup(self.client.drop_database, self.db.name)
        self.collection = self.db[treasury.COLLECTION]
        raw = (treasury.SNAPSHOT / "agencies.json").read_bytes()
        self.digest = hashlib.sha256(raw).hexdigest()
        self.expected = [
            {"_id": f"{self.digest}:{row['toptier_code']}", "source_sha256": self.digest, **row}
            for row in json.loads(raw)
        ]

    def cli(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, str(CLI), *args, "--database", self.db.name],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return json.loads(result.stdout) if result.stdout else result.stderr

    def docs(self):
        return list(self.collection.find().sort("_id", 1))

    def test_empty_first_apply_restart_and_exact_replay(self):
        empty = self.cli("reconcile", code=1)
        self.assertFalse(empty["verified"])
        self.assertEqual(len(empty["missing"]), 5)
        self.assertNotIn(treasury.COLLECTION, self.db.list_collection_names())
        self.assertEqual(self.cli("apply")["inserted"], 5)
        self.assertEqual(self.docs(), self.expected)
        replay = self.cli("apply")
        self.assertEqual((replay["inserted"], replay["already_present"]), (0, 5))
        self.assertTrue(self.cli("reconcile")["verified"])
        self.assertEqual(self.docs(), self.expected)

    def test_interrupted_batch_resumes_only_missing_documents(self):
        # Actual MongoDB validation failure on the third selected code.
        self.db.create_collection(treasury.COLLECTION, validator={"toptier_code": {"$ne": "069"}})
        self.assertIn("validation", self.cli("apply", code=1).lower())
        self.assertEqual(self.docs(), self.expected[:2])
        self.assertEqual(len(self.cli("reconcile", code=1)["missing"]), 3)
        self.db.command("collMod", treasury.COLLECTION, validator={})
        recovered = self.cli("apply")
        self.assertEqual((recovered["inserted"], recovered["already_present"]), (3, 2))
        self.assertEqual(self.docs(), self.expected)

    def test_changed_bytes_with_claimed_or_replaced_digest_leave_database_empty(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "data"
            shutil.copytree(treasury.SNAPSHOT, directory)
            snapshot = directory / "agencies.json"
            rows = json.loads(snapshot.read_bytes())
            rows[0]["agency_name"] = "fault injection"
            snapshot.write_bytes(json.dumps(rows).encode())
            self.assertIn(
                "manifest mismatch", self.cli("apply", "--directory", str(directory), code=1)
            )
            manifest = directory / "SOURCE.json"
            changed = json.loads(manifest.read_bytes())
            changed["sha256"] = hashlib.sha256(snapshot.read_bytes()).hexdigest()
            manifest.write_bytes(json.dumps(changed).encode())
            self.assertIn(
                "pinned Treasury", self.cli("apply", "--directory", str(directory), code=1)
            )
        self.assertEqual(self.docs(), [])

    def test_reconciliation_identifies_and_preserves_conflicts(self):
        self.cli("apply")
        first, second = [doc["_id"] for doc in self.expected[:2]]
        self.collection.update_one({"_id": first}, {"$set": {"abbreviation": "FAULT"}})
        self.collection.delete_one({"_id": second})
        self.collection.insert_one({"_id": "unexpected", "toptier_code": "000"})
        before = self.docs()
        result = self.cli("reconcile", code=1)
        self.assertEqual(result["changed"], [first])
        self.assertEqual(result["missing"], [second])
        self.assertEqual(result["unexpected"], ["unexpected"])
        self.assertIn("existing directory conflict", self.cli("apply", code=1))
        self.assertEqual(self.docs(), before)

    def test_unexpected_integer_and_string_ids_remain_distinguishable(self):
        self.collection.insert_many([{"_id": 42}, {"_id": "42"}, {"_id": Code("42")}])
        before = self.docs()
        result = self.cli("reconcile", code=1)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["unexpected"], ["42", {"$code": "42"}, {"$numberInt": "42"}])
        self.assertIn("existing directory conflict", self.cli("apply", code=1))
        self.assertEqual(self.docs(), before)

    def test_simultaneous_loaders_converge(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: self.cli("apply"), range(3)))
        self.assertEqual(sum(result["inserted"] for result in results), 5)
        self.assertEqual(self.docs(), self.expected)
        self.assertTrue(self.cli("reconcile")["verified"])


if __name__ == "__main__":
    unittest.main()
