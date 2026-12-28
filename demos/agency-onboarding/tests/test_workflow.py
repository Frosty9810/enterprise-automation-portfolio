import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Barrier, Thread
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))

from server import make_handler  # noqa: E402
from source import load_registry  # noqa: E402
from store import Store, WorkflowError  # noqa: E402

TABLES = ("cases", "handoff_outbox", "crm_receipts")


@pytest.fixture
def registry():
    return load_registry(DEMO / "data")


@pytest.fixture
def dsn():
    base_dsn = os.environ["DATABASE_URL"]
    schema = f"onboarding_test_{uuid4().hex}"
    identifier = sql.Identifier(schema)
    with psycopg.connect(base_dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        try:
            yield make_conninfo(base_dsn, options=f"-c search_path={schema}")
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(identifier))


@pytest.fixture
def workflow(dsn, registry):
    store = Store(dsn, *registry)
    store.initialize()
    return store


def booking_rows(dsn):
    with psycopg.connect(dsn) as connection:
        return tuple(
            [row[0] for row in connection.execute(query)]
            for query in (
                sql.SQL("SELECT booking_id FROM {} ORDER BY booking_id").format(
                    sql.Identifier(table)
                )
                for table in TABLES
            )
        )


def approved_queue(store, booking_id, agency_code="012"):
    store.create(booking_id, agency_code)
    store.review(booking_id, "approve")
    return store.enqueue(booking_id)


def test_registry_provenance_and_tamper_detection(registry, tmp_path):
    records, source_sha256 = registry
    assert sorted(records) == ["012", "068", "069", "089", "097"]
    assert records["012"] == {
        "toptier_code": "012",
        "agency_name": "Department of Agriculture",
        "abbreviation": "USDA",
    }
    assert len(source_sha256) == 64
    fixture = DEMO / "data"
    (tmp_path / "SOURCE.json").write_bytes((fixture / "SOURCE.json").read_bytes())
    (tmp_path / "agencies.json").write_bytes((fixture / "agencies.json").read_bytes() + b" ")
    with pytest.raises(ValueError, match="(?i)manifest|sha|hash|digest"):
        load_registry(tmp_path)


def test_intake_idempotency_real_agency_and_conflict(dsn, registry, workflow):
    agencies, source_sha256 = registry
    initial = workflow.create("booking-one", "012")
    assert initial["booking_id"] == "booking-one"
    assert initial["agency_code"] == "012"
    assert initial["agency_name"] == agencies["012"]["agency_name"]
    assert initial["abbreviation"] == agencies["012"]["abbreviation"]
    assert initial["source_sha256"] == source_sha256
    assert initial["decision"] is None
    assert initial["queued"] is False
    assert initial["delivered"] is False
    assert initial["receipt"] is None

    independent_store = Store(dsn, *registry)
    assert independent_store.create("booking-one", "012") == initial
    with pytest.raises(WorkflowError) as conflict:
        independent_store.create("booking-one", "068")
    assert conflict.value.status == 409
    with pytest.raises(WorkflowError) as missing_agency:
        independent_store.create("unknown-booking", "999")
    assert missing_agency.value.status == 404
    assert independent_store.inspect("booking-one") == initial
    assert booking_rows(dsn) == (["booking-one"], [], [])


def test_review_stays_with_its_booking_and_replay_returns_same_receipt(dsn, registry, workflow):
    first = "booking-one"
    second = "booking-two"
    pending = workflow.create(second, "012")
    with pytest.raises(WorkflowError):
        workflow.enqueue(second)
    with pytest.raises(WorkflowError):
        workflow.deliver(second)
    assert workflow.inspect(second) == pending

    queued = approved_queue(workflow, first)
    assert queued["decision"] == "approve"
    assert queued["queued"] is True
    assert queued["delivered"] is False
    assert workflow.enqueue(first) == queued
    assert workflow.inspect(second) == pending
    with pytest.raises(WorkflowError):
        workflow.enqueue(second)
    assert booking_rows(dsn) == ([first, second], [first], [])

    delivered = workflow.deliver(first)
    assert delivered["delivered"] is True
    agencies, source_sha256 = registry
    assert delivered["receipt"] == {
        "booking_id": first,
        "agency_code": "012",
        "agency_name": agencies["012"]["agency_name"],
        "source_sha256": source_sha256,
    }
    fresh_store = Store(dsn, *registry)
    assert fresh_store.deliver(first)["receipt"] == delivered["receipt"]
    assert fresh_store.inspect(first) == delivered
    assert fresh_store.inspect(second) == pending
    assert booking_rows(dsn) == ([first, second], [first], [first])


def test_hold_blocks_queued_delivery_and_delivered_review_cannot_be_rewritten(dsn, workflow):
    booking = "booking-held"
    approved_queue(workflow, booking)
    held = workflow.review(booking, "hold")
    assert held["decision"] == "hold"
    assert held["receipt"] is None
    with pytest.raises(WorkflowError):
        workflow.deliver(booking)
    assert workflow.inspect(booking) == held
    assert booking_rows(dsn) == ([booking], [booking], [])

    workflow.review(booking, "approve")
    workflow.enqueue(booking)
    delivered = workflow.deliver(booking)
    assert delivered["delivered"] is True
    assert delivered["receipt"] is not None
    with pytest.raises(WorkflowError) as conflict:
        workflow.review(booking, "hold")
    assert conflict.value.status == 409
    assert workflow.inspect(booking) == delivered
    assert workflow.deliver(booking)["receipt"] == delivered["receipt"]
    assert booking_rows(dsn) == ([booking], [booking], [booking])


def test_stale_registry_blocks_progress_but_preserves_history(dsn, registry, workflow):
    pending = "booking-pending"
    done = "booking-done"
    expected_pending = approved_queue(workflow, pending)
    approved_queue(workflow, done)
    expected_done = workflow.deliver(done)
    agencies, original_sha256 = registry
    # Model a verified but different source snapshot without a live download.
    replacement_sha256 = ("0" if original_sha256[0] != "0" else "1") + original_sha256[1:]
    changed_store = Store(dsn, agencies, replacement_sha256)

    for operation in (
        lambda: changed_store.review(pending, "approve"),
        lambda: changed_store.enqueue(pending),
        lambda: changed_store.deliver(pending),
    ):
        with pytest.raises(WorkflowError) as stale:
            operation()
        assert stale.value.status == 409

    assert changed_store.inspect(pending) == expected_pending
    assert changed_store.inspect(done) == expected_done
    assert changed_store.deliver(done)["receipt"] == expected_done["receipt"]
    assert changed_store.review(pending, "hold") == {**expected_pending, "decision": "hold"}
    assert booking_rows(dsn) == ([done, pending], [done, pending], [done])


def test_database_error_rolls_back_receipt_and_allows_retry(dsn, workflow):
    booking = "booking-retry"
    original = approved_queue(workflow, booking)
    with psycopg.connect(dsn) as connection:
        connection.execute("""
            CREATE FUNCTION reject_receipt_for_test() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'injected transactional failure';
            END;
            $$
            """)
        connection.execute("""
            CREATE TRIGGER reject_receipt AFTER INSERT ON crm_receipts
            FOR EACH ROW EXECUTE FUNCTION reject_receipt_for_test()
            """)

    with pytest.raises((psycopg.Error, WorkflowError)):
        workflow.deliver(booking)
    assert workflow.inspect(booking) == original
    assert booking_rows(dsn) == ([booking], [booking], [])

    with psycopg.connect(dsn) as connection:
        connection.execute("DROP TRIGGER reject_receipt ON crm_receipts")
    completed = workflow.deliver(booking)
    assert completed["receipt"] is not None
    assert completed["delivered"] is True
    assert workflow.deliver(booking)["receipt"] == completed["receipt"]
    assert booking_rows(dsn) == ([booking], [booking], [booking])


def test_concurrent_delivery_replays_one_receipt(dsn, registry, workflow):
    booking = "booking-concurrent"
    approved_queue(workflow, booking, "089")
    starting_line = Barrier(2, timeout=10)

    def deliver():
        independent_store = Store(dsn, *registry)
        starting_line.wait()
        return independent_store.deliver(booking)

    with ThreadPoolExecutor(max_workers=2) as executor:
        one = executor.submit(deliver)
        two = executor.submit(deliver)
        first, second = one.result(timeout=15), two.result(timeout=15)

    assert first["delivered"] and second["delivered"]
    assert first["receipt"] is not None
    assert first["receipt"] == second["receipt"]
    assert workflow.inspect(booking)["receipt"] == first["receipt"]
    assert booking_rows(dsn) == ([booking], [booking], [booking])


def test_http_requires_exact_intake_fields_and_separate_approval(dsn, workflow):
    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(workflow)) as http:
        server = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        server.start()

        def request(method, path, body=None):
            with closing(HTTPConnection("127.0.0.1", http.server_port, timeout=5)) as connection:
                arguments = {}
                if body is not None:
                    arguments = {
                        "body": json.dumps(body),
                        "headers": {"Content-Type": "application/json"},
                    }
                connection.request(method, path, **arguments)
                response = connection.getresponse()
                return response.status, json.load(response)

        try:
            intake = {"booking_id": "booking-http", "agency_code": "012"}
            status, _ = request("POST", "/cases", {**intake, "decision": "approve"})
            assert status == 400
            assert booking_rows(dsn) == ([], [], [])

            status, original = request("POST", "/cases", intake)
            assert status == 200
            assert original["decision"] is None
            status, _ = request("POST", "/deliver", {"booking_id": "booking-http"})
            assert status == 409
            status, inspection = request("GET", "/cases/booking-http")
            assert status == 200
            assert inspection == original
            assert booking_rows(dsn) == (["booking-http"], [], [])
        finally:
            http.shutdown()
            server.join(timeout=5)
