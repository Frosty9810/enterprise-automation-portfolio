"""Check that replay rejects a changed historical source or a changed case result.

>>> query("first-results.json", "SELECT count(*), count(DISTINCT value ->> '$.id') "
...       "FROM json_each(?, '$.cases')")
[(24, 24)]
"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import replay


class ReplayTests(unittest.TestCase):
    def test_archive_validates_all_original_pins_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "sources.json"
            restored = Path(tmp) / "restored"
            sources = {name: f"# {name}\n" for name in replay.PYTHON_SOURCES}
            pins = {name: hashlib.sha256(src.encode()).hexdigest() for name, src in sources.items()}
            for bad in (sources | {"test_score.py": "different"}, sources | {"extra.py": ""}):
                archive.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(ValueError):
                    replay.restore_sources(archive, pins, restored)
                self.assertFalse(restored.exists())
            archive.write_text(json.dumps(sources), encoding="utf-8")
            replay.restore_sources(archive, pins, restored)
            for name, expected in sources.items():
                self.assertEqual((restored / name).read_bytes(), expected.encode())

    def test_run_hashes_are_verified_even_when_allowed_to_differ(self):
        with tempfile.TemporaryDirectory() as tmp:
            predictions = Path(tmp) / "predictions.json"
            scores = Path(tmp) / "scores.json"
            predictions.write_bytes(b'{"engine_sha256":"engine"}')
            original = {
                "engine_sha256": "engine",
                "predictions_sha256": hashlib.sha256(predictions.read_bytes()).hexdigest(),
                "baseline_sha256": "baseline",
            }
            for key in original:
                with self.subTest(key=key):
                    scores.write_text(json.dumps(original | {key: "wrong"}), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        replay.read_run("engine", predictions, scores, "baseline")
            scores.write_text(json.dumps(original), encoding="utf-8")
            self.assertEqual(
                replay.read_run("engine", predictions, scores, "baseline")[1], original
            )
            predictions.write_bytes(b'{"engine_sha256":"wrong"}')
            with self.assertRaisesRegex(ValueError, "engine digest"):
                replay.read_run("engine", predictions, scores, "baseline")

    def test_only_verified_top_level_identities_may_change(self):
        fields = ("engine_sha256", "predictions_sha256")
        original = {
            "engine_sha256": "original",
            "predictions_sha256": "first",
            "cases": [{"engine_sha256": "citation", "correct": True}],
            "baselines": ["record-a"],
        }
        maintained = original | {"engine_sha256": "maintained", "predictions_sha256": "second"}
        replay.compare_results(original, maintained, fields)
        for difference in (
            {"cases": [{"engine_sha256": "changed", "correct": True}]},
            {"cases": [{"engine_sha256": "citation", "correct": 1}]},
            {"baselines": ["record-b"]},
            {"unrecognized": True},
        ):
            with self.subTest(difference=difference), self.assertRaises(ValueError):
                replay.compare_results(original, maintained | difference, fields)


if __name__ == "__main__":
    unittest.main()
