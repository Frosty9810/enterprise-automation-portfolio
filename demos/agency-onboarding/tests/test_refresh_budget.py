"""Exercise Treasury refresh policy with local fault injection and the frozen snapshot."""

import io
import shutil
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import source


class Response(io.BytesIO):
    status = 200

    def __init__(self, body, length=None):
        super().__init__(body)
        self.headers = {} if length is None else {"Content-Length": str(length)}
        self.read_sizes = []

    def read(self, size=-1):
        self.read_sizes.append(size)
        return super().read(size)


class TreasuryRefreshTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dataset = self.root / "data"
        shutil.copytree(source.ROOT / "data", self.dataset)
        cache = patch.object(source, "STATE_DIR", self.root / "state")
        cache.start()
        self.addCleanup(cache.stop)
        self.manifest = source.decode((self.dataset / source.MANIFEST_NAME).read_bytes())
        self.retrieved = source.parse_utc(self.manifest["retrieved_at"])
        self.start = datetime(2030, 1, 1, tzinfo=UTC)
        self.limit = self.manifest["retrieval_budget"]["max_bytes"]

    def test_exact_declared_byte_budget(self):
        response = Response(b"x" * self.limit, self.limit)
        with patch.object(source, "build_opener") as make:
            make.return_value.open.return_value = response
            self.assertEqual(len(source.fetch()), self.limit)
            make.return_value.open.assert_called_once()
        self.assertEqual(response.read_sizes, [self.limit])

    def test_over_budget_declared_length_skips_body(self):
        response = Response(b"x", self.limit + 1)
        with patch.object(source, "build_opener") as make:
            make.return_value.open.return_value = response
            with self.assertRaisesRegex(ValueError, "byte budget"):
                source.fetch()
        self.assertEqual(response.read_sizes, [])

    def test_unframed_overflow_reads_at_most_budget(self):
        response = Response(b"x" * (self.limit + 10))
        with patch.object(source, "build_opener") as make:
            make.return_value.open.return_value = response
            with self.assertRaisesRegex(ValueError, "byte budget"):
                source.fetch()
        self.assertEqual(response.read_sizes, [self.limit])

    def test_failed_attempt_counts_across_directories_at_interval_boundary(self):
        interval = timedelta(seconds=self.manifest["retrieval_budget"]["min_interval_seconds"])
        with patch.object(source, "fetch", side_effect=OSError("injected offline")) as fetch:
            for offset, error in [
                (timedelta(), OSError),
                (interval - timedelta(microseconds=1), ValueError),
                (interval, OSError),
            ]:
                with self.assertRaises(error):
                    source.refresh(
                        self.root / str(offset.total_seconds()), clock=lambda: self.start + offset
                    )
            self.assertEqual(fetch.call_count, 2)
        self.assertFalse((source.STATE_DIR / "active").exists())

    def test_overlapping_attempt_is_refused_before_fetch(self):
        with source.refresh_slot(self.start), patch.object(source, "fetch") as fetch:
            with self.assertRaisesRegex(ValueError, "already active"):
                source.refresh(self.dataset, clock=lambda: self.start + timedelta(hours=1))
            fetch.assert_not_called()

    def test_redirect_consumes_only_one_loopback_request(self):
        paths = []

        class Redirect(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/other")
                self.end_headers()

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Redirect) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/source"
                with patch.object(source, "URL", url), self.assertRaises(HTTPError) as redirect:
                    source.refresh(self.root / "redirect-test", clock=lambda: self.start)
                redirect.exception.close()
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(paths, ["/source"])

    def test_freshness_boundary_and_historical_replay(self):
        cutoff = self.retrieved + timedelta(days=self.manifest["stale_after_days"])
        source.load_registry(self.dataset, fresh_at=cutoff - timedelta(microseconds=1))
        for as_of in (
            cutoff,
            cutoff + timedelta(seconds=1),
            self.retrieved - timedelta(microseconds=1),
        ):
            with self.assertRaisesRegex(ValueError, "stale or"):
                source.load_registry(self.dataset, fresh_at=as_of)
        rows, _ = source.load_registry(self.dataset)
        self.assertEqual(len(rows), 5)

    def test_manifest_policy_cannot_raise_source_limits(self):
        for key, value in [
            ("max_requests", 2),
            ("min_interval_seconds", 0),
            ("max_bytes", self.limit + 1),
        ]:
            original = self.manifest["retrieval_budget"][key]
            self.manifest["retrieval_budget"][key] = value
            (self.dataset / source.MANIFEST_NAME).write_bytes(source.encode(self.manifest))
            with self.assertRaisesRegex(ValueError, "policy mismatch"):
                source.load_registry(self.dataset, fresh_at=self.retrieved)
            self.manifest["retrieval_budget"][key] = original
        self.manifest["stale_after_days"] += 1
        (self.dataset / source.MANIFEST_NAME).write_bytes(source.encode(self.manifest))
        with self.assertRaisesRegex(ValueError, "policy mismatch"):
            source.load_registry(self.dataset, fresh_at=self.retrieved)

    def test_tampered_budget_blocks_refresh_before_open(self):
        self.manifest["retrieval_budget"]["max_requests"] = 2
        (self.dataset / source.MANIFEST_NAME).write_bytes(source.encode(self.manifest))
        with (
            patch.object(source, "fetch") as fetch,
            self.assertRaisesRegex(ValueError, "policy mismatch"),
        ):
            source.refresh(self.dataset, clock=lambda: self.start)
        fetch.assert_not_called()

    def test_missing_policy_requires_a_separate_refresh_destination(self):
        del self.manifest["retrieval_budget"], self.manifest["stale_after_days"]
        (self.dataset / source.MANIFEST_NAME).write_bytes(source.encode(self.manifest))
        with (
            patch.object(source, "fetch") as fetch,
            self.assertRaisesRegex(ValueError, "policy mismatch"),
        ):
            source.refresh(self.dataset, clock=lambda: self.start)
        fetch.assert_not_called()
        self.assertEqual(len(source.load_registry(self.dataset)[0]), 5)

    def test_other_source_cannot_be_overwritten_with_matching_policy(self):
        self.manifest["url"] = "https://example.invalid/another-source"
        manifest_file = self.dataset / source.MANIFEST_NAME
        snapshot_file = self.dataset / source.SNAPSHOT_NAME
        original_manifest = source.encode(self.manifest)
        original_snapshot = snapshot_file.read_bytes()
        manifest_file.write_bytes(original_manifest)
        with (
            patch.object(source, "fetch") as fetch,
            self.assertRaisesRegex(ValueError, "different source"),
        ):
            source.refresh(self.dataset, clock=lambda: self.start)
        fetch.assert_not_called()
        self.assertFalse(source.STATE_DIR.exists())
        self.assertEqual(manifest_file.read_bytes(), original_manifest)
        self.assertEqual(snapshot_file.read_bytes(), original_snapshot)
