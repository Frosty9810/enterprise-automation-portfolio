"""Negative checks on a copy of the publisher's release."""

import hashlib
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from verify import DATA, read_release


class ReleaseTests(unittest.TestCase):
    def test_changed_csv_rejected_even_if_manifest_is_rehashed(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            shutil.copy(DATA / "SOURCE.json", directory)
            raw = (DATA / "after.csv").read_bytes() + b"\n"
            (directory / "after.csv").write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "pinned release"):
                read_release("after", directory)
            manifest = json.loads((directory / "SOURCE.json").read_bytes())
            manifest["releases"]["after"]["sha256"] = hashlib.sha256(raw).hexdigest()
            (directory / "SOURCE.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "pinned release"):
                read_release("after", directory)
