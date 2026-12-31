"""Exercise both refresh commands without making network requests.

Check the source-file paths and byte sizes a successful USGS refresh must account for.

>>> query("inputs/usgs/sources.json",
...       "SELECT value ->> '$.snapshot', value ->> '$.octets' "
...       "FROM json_each(?) ORDER BY key")
[('snapshots/api.html', 36735), ('snapshots/comcat.html', 72482)]
"""

import ast
import doctest
import errno
import importlib.util
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

DEMO = Path(__file__).resolve().parent


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, DEMO / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


records = load("catalog_records_capture", "inputs/records/capture.py")
usgs = load("catalog_usgs_capture", "inputs/usgs/verify.py")
from capture_publication import staged_capture  # noqa: E402


class FrozenSqlExamples(unittest.TestCase):
    def test_seven_module_examples(self):
        files = (
            "inputs/capture_publication.py",
            "inputs/records/capture.py",
            "inputs/records/verify.py",
            "inputs/usgs/verify.py",
            "audit/independent_score.py",
            "audit/test_independent_score.py",
            "test_capture.py",
        )
        with closing(sqlite3.connect(":memory:")) as db:

            def query(relative, statement):
                document = (DEMO / relative).read_text(encoding="utf-8")
                return db.execute(statement, (document,)).fetchall()

            for relative in files:
                with self.subTest(module=relative):
                    source = (DEMO / relative).read_text(encoding="utf-8")
                    doc = ast.get_docstring(ast.parse(source)) or ""
                    example = doctest.DocTestParser().get_doctest(
                        doc, {"query": query}, relative, relative, 0
                    )
                    messages = []
                    result = doctest.DocTestRunner().run(example, out=messages.append)
                    self.assertGreater(result.attempted, 0)
                    self.assertEqual(result.failed, 0, "".join(messages))


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.destination = self.directory / "capture"

    def capture_records(self):
        with patch.object(sys, "argv", ["capture.py", str(self.destination)]):
            records.main()

    def offline_record(self, args, **kwargs):
        name = Path(args[args.index("--output") + 1])
        name.write_bytes((DEMO / "inputs" / "records" / "captures" / name.name).read_bytes())
        return subprocess.CompletedProcess(args, 0, args[-1] + "\napplication/octet-stream")

    def offline_usgs(self, request, **kwargs):
        source = next(key for key, value in usgs.URLS.items() if value == request.full_url)
        reply = io.BytesIO((usgs.ROOT / "snapshots" / (source + ".html")).read_bytes())
        reply.headers = {"Content-Type": "text/html"}
        return reply

    def test_existing_destination_is_untouched_by_both_commands(self):
        self.destination.mkdir()
        for fetch in (self.capture_records, lambda: usgs.refresh(self.destination)):
            with self.subTest(fetch=fetch), self.assertRaises(FileExistsError):
                fetch()
            self.assertEqual(list(self.destination.iterdir()), [])

    def test_failed_record_capture_cleans_owned_workspace_and_retries(self):
        calls = 0

        def fail_second(args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise TimeoutError("simulated fetch interruption")
            return self.offline_record(args)

        with patch.object(records.subprocess, "run", fail_second), self.assertRaises(TimeoutError):
            self.capture_records()
        self.assertEqual(list(self.directory.iterdir()), [])
        with patch.object(records.subprocess, "run", self.offline_record):
            self.capture_records()
        self.assertEqual(
            set(json.loads((self.destination / "capture.json").read_bytes())), set(records.QUERIES)
        )

    def test_partial_marker_write_is_rolled_back_and_capture_can_retry(self):
        original_open = Path.open
        marker = self.destination / "capture.json"
        writes = 0

        class InterruptedFile(io.FileIO):
            def write(self, data):
                nonlocal writes
                writes += 1
                if writes == 1:
                    return super().write(data[:1])
                if writes == 2:
                    raise OSError(errno.ENOSPC, "simulated full disk")
                return super().write(data)

        def open_with_interruption(path, mode="r", buffering=-1, **kwargs):
            if path == marker and mode == "xb":
                raw = InterruptedFile(path, mode)
                return raw if buffering == 0 else io.BufferedWriter(raw)
            return original_open(path, mode, buffering=buffering, **kwargs)

        with patch.object(records.subprocess, "run", self.offline_record):
            with (
                patch.object(Path, "open", open_with_interruption),
                self.assertRaises(OSError) as raised,
            ):
                self.capture_records()
            self.assertEqual(raised.exception.errno, errno.ENOSPC)
            self.assertFalse(self.destination.exists())
            self.capture_records()
        self.assertEqual(set(json.loads(marker.read_bytes())), set(records.QUERIES))

    def test_failed_usgs_capture_cleans_owned_workspace_and_retries(self):
        def fail_second(request, **kwargs):
            if request.full_url == usgs.URLS["api"]:
                raise TimeoutError("simulated fetch interruption")
            return self.offline_usgs(request)

        with patch.object(usgs, "urlopen", fail_second), self.assertRaises(TimeoutError):
            usgs.refresh(self.destination)
        self.assertEqual(list(self.directory.iterdir()), [])
        with patch.object(usgs, "urlopen", self.offline_usgs):
            usgs.refresh(self.destination)
        usgs.verify(self.destination)
        self.assertTrue(
            json.loads((self.destination / "receipt.json").read_bytes())["matches_frozen_passages"]
        )

    def test_colliding_file_preserves_other_writer_and_rolls_back_only_published_files(self):
        with (
            self.assertRaises(FileExistsError),
            staged_capture(self.destination, "receipt.json") as staged,
        ):
            (staged / "a").write_bytes(b"our first file")
            (staged / "b").write_bytes(b"our second file")
            (staged / "receipt.json").write_bytes(b"complete")
            (self.destination / "b").write_bytes(b"another writer")
        self.assertEqual([f.name for f in self.destination.iterdir()], ["b"])
        self.assertEqual((self.destination / "b").read_bytes(), b"another writer")

    def test_replaced_reservation_stays_untouched(self):
        with (
            self.assertRaises(FileExistsError),
            staged_capture(self.destination, "receipt.json") as staged,
        ):
            self.destination.rename(self.directory / "moved")
            self.destination.mkdir()
            (staged / "receipt.json").write_bytes(b"complete")
        self.assertEqual(list(self.destination.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
