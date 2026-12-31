"""Run the agency onboarding workflow on a disposable local PostgreSQL instance."""

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg
from source import load_registry
from store import Store, WorkflowError

DATA_DIR = Path(__file__).resolve().parent / "data"
MAX_BODY_BYTES = 2048


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def parse_body(raw, expected_keys):
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, RecursionError) as exc:
        raise WorkflowError(400, "invalid JSON body") from exc
    if (
        type(body) is not dict
        or body.keys() != expected_keys
        or any(type(value) is not str for value in body.values())
    ):
        raise WorkflowError(400, "expected an object with the exact string fields")
    return body


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def _respond(self, status, result):
            raw = json.dumps(result, ensure_ascii=True).encode("utf-8")
            self.close_connection = True
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _request_body(self, expected_keys):
            if self.headers.get_content_type() != "application/json":
                raise WorkflowError(400, "Content-Type must be application/json")
            lengths = self.headers.get_all("Content-Length", [])
            if (
                self.headers.get("Transfer-Encoding") is not None
                or len(lengths) != 1
                or not lengths[0].isascii()
                or not lengths[0].isdecimal()
                or len(lengths[0]) > 4
            ):
                raise WorkflowError(400, "invalid Content-Length")
            length = int(lengths[0])
            if not 0 < length <= MAX_BODY_BYTES:
                raise WorkflowError(400, "request body length is out of bounds")
            try:
                raw = self.rfile.read(length)
            except TimeoutError as exc:
                raise WorkflowError(400, "request body timed out") from exc
            if len(raw) != length:
                raise WorkflowError(400, "request body is truncated")
            return parse_body(raw, expected_keys)

        def _handle(self, callback):
            try:
                result = callback()
            except WorkflowError as exc:
                self._respond(exc.status, {"error": str(exc)})
            except psycopg.Error:
                self._respond(500, {"error": "database operation failed"})
            else:
                self._respond(200, result)

        def do_GET(self):
            prefix = "/cases/"
            if self.path.startswith(prefix):
                self._handle(lambda: store.inspect(self.path[len(prefix) :]))
            else:
                self._respond(404, {"error": "route not found"})

        def do_POST(self):
            routes = {
                "/cases": (store.create, {"booking_id", "agency_code"}),
                "/review": (store.review, {"booking_id", "decision"}),
                "/enqueue": (store.enqueue, {"booking_id"}),
                "/deliver": (store.deliver, {"booking_id"}),
            }
            route = routes.get(self.path)
            if route is None:
                self._respond(404, {"error": "route not found"})
                return
            operation, keys = route
            self._handle(lambda: operation(**self._request_body(keys)))

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="loopback port (0 picks a free port)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        parser.error("DATABASE_URL is required")
    try:
        registry, source_sha256 = load_registry(DATA_DIR)
        store = Store(dsn, registry, source_sha256)
        store.initialize()
        with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store)) as http:
            print(json.dumps({"port": http.server_port}), flush=True)
            http.serve_forever()
    except (OSError, psycopg.Error, ValueError):
        parser.exit(1, "agency onboarding service could not start\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
