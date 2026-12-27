"""Exercise the FastAPI routes, SQLite invariants and loopback CLI entry point."""

import json
import re
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient
from ingestion import BillingEvent, Store, create_app

HERE = Path(__file__).resolve().parents[1]
TENANT = "tenant-a"
BASE = f"/v1/tenants/{TENANT}"
BILLING = {
    "event_id": "event-1",
    "kind": "invoice_paid",
    "currency": "USD",
    "amount_minor": 1200,
}
CRM = {
    "event_id": "event-1",
    "kind": "lifecycle_changed",
    "contact_id": "contact-1",
    "lifecycle": "salesqualifiedlead",
}


def table_counts(path):
    with closing(sqlite3.connect(path)) as conn:
        return tuple(
            conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("receipts", "effects", "audit")
        )


@pytest.mark.parametrize(
    ("provider", "payload"),
    [
        ("billing", dict(BILLING, amount_minor=True)),
        ("billing", dict(BILLING, amount_minor="1200")),
        ("billing", dict(BILLING, amount_minor=1200.0)),
        ("billing", dict(BILLING, amount_minor=0)),
        ("billing", dict(BILLING, amount_minor=1_000_000_001)),
        ("billing", dict(BILLING, currency="usd")),
        ("billing", dict(BILLING, event_id="bad/id")),
        ("billing", dict(BILLING, kind="lifecycle_changed")),
        ("billing", dict(BILLING, extra=1)),
        ("billing", {key: value for key, value in BILLING.items() if key != "amount_minor"}),
        ("crm", dict(CRM, contact_id=1)),
        ("crm", dict(CRM, lifecycle="unknown")),
        ("crm", dict(CRM, amount_minor=5)),
        ("crm", BILLING),
    ],
)
def test_strict_intake_rejects_invalid_payloads(tmp_path, provider, payload):
    path = tmp_path / "ledger.db"
    with TestClient(create_app(path)) as client:
        response = client.post(f"{BASE}/events/{provider}", json=payload)
        assert response.status_code == 422
    assert table_counts(path) == (0, 0, 0)


def test_replay_conflict_and_tenant_provider_namespaces(tmp_path):
    path = tmp_path / "ledger.db"
    with TestClient(create_app(path)) as client:
        first = client.post(f"{BASE}/events/billing", json=BILLING)
        assert first.status_code == 201
        replay = client.post(f"{BASE}/events/billing", json=dict(reversed(BILLING.items())))
        assert replay.status_code == 200
        assert replay.json() == first.json()
        conflicting = client.post(f"{BASE}/events/billing", json=dict(BILLING, amount_minor=999))
        assert conflicting.status_code == 409
        assert table_counts(path) == (1, 1, 1)
        assert client.post(f"{BASE}/events/crm", json=CRM).status_code == 201
        assert client.post("/v1/tenants/tenant-b/events/billing", json=BILLING).status_code == 201
    assert table_counts(path) == (3, 3, 3)


def test_sql_summary_separates_tenant_provider_currency_and_kind(tmp_path):
    path = tmp_path / "ledger.db"
    with TestClient(create_app(path)) as client:
        events = [
            BILLING,
            dict(BILLING, event_id="event-2", amount_minor=300),
            dict(BILLING, event_id="event-3", currency="EUR"),
            dict(BILLING, event_id="event-4", kind="invoice_issued"),
        ]
        for event in events:
            assert client.post(f"{BASE}/events/billing", json=event).status_code == 201
        assert client.post(f"{BASE}/events/crm", json=CRM).status_code == 201
        assert client.post("/v1/tenants/tenant-b/events/billing", json=BILLING).status_code == 201
        summary = client.get(f"{BASE}/summary")
        assert summary.status_code == 200
        assert len(summary.json()) == 4
        assert {
            (row["provider"], row["kind"], row["currency"], row["count"], row["total_minor"])
            for row in summary.json()
        } == {
            ("billing", "invoice_paid", "USD", 2, 1500),
            ("billing", "invoice_paid", "EUR", 1, 1200),
            ("billing", "invoice_issued", "USD", 1, 1200),
            ("crm", "lifecycle_changed", None, 1, None),
        }
        assert client.get("/v1/tenants/no-events/summary").json() == []


def test_concurrent_deliveries_use_separate_connections(tmp_path):
    path = tmp_path / "ledger.db"
    stores = [Store(path), Store(path)]
    ready = Barrier(2)

    def deliver(store):
        ready.wait(timeout=5)
        return store.apply(TENANT, "billing", BillingEvent.model_validate(BILLING))

    with ThreadPoolExecutor(max_workers=2) as executor:
        calls = [executor.submit(deliver, store) for store in stores]
        [(first, replay_a), (second, replay_b)] = [call.result(timeout=10) for call in calls]
    assert first == second
    assert sorted((replay_a, replay_b)) == [False, True]
    assert table_counts(path) == (1, 1, 1)


def run_with(tmp_path, handler, provider="billing", path=None):
    path = path or tmp_path / "ledger.db"
    delays = []
    with TestClient(
        create_app(path, transport=httpx.MockTransport(handler), sleep=delays.append)
    ) as client:
        response = client.post(f"{BASE}/imports/{provider}")
        assert response.status_code == 201, response.text
        report = response.json()
        assert client.get(f"{BASE}/reports/{report['id']}").json() == report
        assert client.get(f"/v1/tenants/tenant-b/reports/{report['id']}").status_code == 404
    return report, delays


def page(events, cursor=None):
    return httpx.Response(200, json={"events": events, "next_cursor": cursor})


def test_import_pages_and_report_survive_reopening(tmp_path):
    path = tmp_path / "ledger.db"
    seen = []

    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "provider.invalid"
        assert request.url.path == "/crm/events"
        assert request.url.params["tenant"] == TENANT
        seen.append(request.url.params.get("cursor"))
        match seen[-1]:
            case None:
                return page([CRM], "next-page")
            case "next-page":
                return page([dict(CRM, event_id="event-2", lifecycle="customer")])
        pytest.fail(f"unexpected cursor: {seen[-1]!r}")

    report, delays = run_with(tmp_path, handler, provider="crm", path=path)
    assert seen == [None, "next-page"]
    assert delays == []
    assert (report["status"], report["pages"], report["applied"], report["replayed"]) == (
        "success",
        2,
        2,
        0,
    )
    with TestClient(create_app(path)) as reopened:
        assert reopened.get(f"{BASE}/reports/{report['id']}").json() == report
    assert table_counts(path) == (2, 2, 2)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute(
            """
            SELECT r.event_id, e.subject, e.lifecycle
            FROM receipts r JOIN effects e USING (receipt_id)
            ORDER BY r.event_id
            """
        ).fetchall() == [
            ("event-1", "contact-1", "qualified"),
            ("event-2", "contact-1", "customer"),
        ]


def test_429_recovers_and_obeys_bounded_retry_after(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "999"})
        return page([BILLING])

    report, delays = run_with(tmp_path, handler)
    assert len(calls) == 2
    assert calls[0] == calls[1]
    assert delays == [1]
    assert (report["status"], report["retries"], report["applied"]) == ("success", 1, 1)
    assert [attempt["outcome"] for attempt in report["attempts"]] == ["retry", "ok"]
    assert [attempt["status_code"] for attempt in report["attempts"]] == [429, 200]
    assert report["attempts"][0]["delay_ms"] == 1000


@pytest.mark.parametrize("failure", ["429", "timeout"])
def test_retry_exhaustion_persists_attempts_without_effect(tmp_path, failure):
    calls = []

    def handler(request):
        calls.append(request)
        assert request.extensions["timeout"]["read"] == 0.75
        if failure == "timeout":
            raise httpx.ReadTimeout("fixture timeout", request=request)
        return httpx.Response(429, headers={"Retry-After": "0"})

    path = tmp_path / "ledger.db"
    report, delays = run_with(tmp_path, handler, path=path)
    assert len(calls) == 3
    assert len(delays) == 2
    assert all(0 <= delay <= 1 for delay in delays)
    if failure == "429":
        assert delays == [0, 0]
    assert (report["status"], report["retries"], report["applied"]) == ("failure", 2, 0)
    assert report["error"] == "retries_exhausted"
    assert [attempt["outcome"] for attempt in report["attempts"]] == [
        "retry",
        "retry",
        "exhausted",
    ]
    status = 429 if failure == "429" else None
    assert [attempt["status_code"] for attempt in report["attempts"]] == [status] * 3
    reason = "http" if failure == "429" else "timeout"
    assert [attempt["reason"] for attempt in report["attempts"]] == [reason] * 3
    assert Store(path).report(TENANT, report["id"]) == report
    assert table_counts(path) == (0, 0, 0)


@pytest.mark.parametrize(
    ("failure", "error"),
    [
        ("http", "provider_http"),
        ("redirect", "provider_http"),
        ("bad-event", "invalid_event"),
        ("bad-json", "invalid_page"),
        ("bad-encoding", "invalid_page"),
        ("bad-cursor", "invalid_page"),
    ],
)
def test_permanent_provider_errors_do_not_retry(tmp_path, failure, error):
    calls = []

    def handler(request):
        calls.append(request)
        match failure:
            case "http":
                return httpx.Response(401)
            case "redirect":
                return httpx.Response(302, headers={"Location": "https://other.invalid"})
            case "bad-event":
                return page([dict(BILLING, amount_minor=True)])
            case "bad-json":
                return httpx.Response(200, content=b"not-json")
            case "bad-encoding":
                return httpx.Response(
                    200, content=b"not-gzip", headers={"Content-Encoding": "gzip"}
                )
            case _:
                return page([BILLING], "not/a/token")

    report, delays = run_with(tmp_path, handler)
    assert len(calls) == 1
    assert delays == []
    assert (report["status"], report["retries"], report["applied"]) == ("failure", 0, 0)
    assert report["error"] == error
    if failure == "bad-encoding":
        assert [(row["outcome"], row["reason"]) for row in report["attempts"]] == [
            ("permanent", "decoding_error")
        ]
    assert table_counts(tmp_path / "ledger.db") == (0, 0, 0)


def test_repeated_cursor_saves_partial_run_and_prior_commit(tmp_path):
    path = tmp_path / "ledger.db"
    seen = []

    def handler(request):
        cursor = request.url.params.get("cursor")
        seen.append(cursor)
        if cursor is None:
            return page([BILLING], "again")
        return page([dict(BILLING, event_id="event-2")], "again")

    report, delays = run_with(tmp_path, handler, path=path)
    assert seen == [None, "again"]
    assert delays == []
    assert (report["status"], report["pages"], report["applied"]) == ("partial", 1, 1)
    assert report["error"] == "repeated_cursor"
    assert Store(path).report(TENANT, report["id"]) == report
    assert table_counts(path) == (1, 1, 1)
    with TestClient(create_app(path)) as client:
        assert client.post(f"{BASE}/events/billing", json=BILLING).status_code == 200
        second = dict(BILLING, event_id="event-2")
        assert client.post(f"{BASE}/events/billing", json=second).status_code == 201


def test_import_counts_replay_and_conflict_without_mutating_effects(tmp_path):
    path = tmp_path / "ledger.db"
    with TestClient(create_app(path)) as client:
        assert client.post(f"{BASE}/events/billing", json=BILLING).status_code == 201
    seen = []

    def handler(request):
        cursor = request.url.params.get("cursor")
        seen.append(cursor)
        if cursor is None:
            return page([dict(reversed(BILLING.items()))], "conflicting-page")
        return page([dict(BILLING, amount_minor=999)])

    report, delays = run_with(tmp_path, handler, path=path)
    assert seen == [None, "conflicting-page"]
    assert delays == []
    assert (report["status"], report["applied"], report["replayed"], report["conflicts"]) == (
        "partial",
        0,
        1,
        1,
    )
    assert report["error"] == "conflict"
    assert table_counts(path) == (1, 1, 1)


def test_paging_stops_at_its_cap(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url.params.get("cursor"))
        return page([], f"page-{len(calls) + 1}")

    report, delays = run_with(tmp_path, handler)
    assert calls == [None, "page-2", "page-3", "page-4", "page-5"]
    assert (report["status"], report["pages"]) == ("partial", 5)
    assert report["error"] == "page_limit"
    assert delays == []


def test_sql_trigger_rolls_back_event_and_run_counter(tmp_path):
    path = tmp_path / "ledger.db"
    store = Store(path)
    run_id = store.start_run(TENANT, "billing")
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("""
            CREATE TRIGGER fail_counter BEFORE UPDATE OF applied ON runs
            BEGIN
                SELECT RAISE(ABORT, 'test counter failure');
            END
        """)
        conn.commit()
    with pytest.raises(sqlite3.IntegrityError, match="test counter failure"):
        store.apply(TENANT, "billing", BillingEvent.model_validate(BILLING), run_id=run_id)
    assert table_counts(path) == (0, 0, 0)
    assert store.report(TENANT, run_id)["applied"] == 0
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("DROP TRIGGER fail_counter")
        conn.commit()
    assert (
        store.apply(TENANT, "billing", BillingEvent.model_validate(BILLING), run_id=run_id)[1]
        is False
    )
    assert table_counts(path) == (1, 1, 1)
    assert store.report(TENANT, run_id)["applied"] == 1


def cli_command(path, *args):
    return [sys.executable, "-m", "ingestion", "--db", str(path), *args]


def test_real_cli_restart_persists_reordered_receipt(tmp_path):
    path = tmp_path / "ledger.db"
    event = tmp_path / "event.json"
    command = cli_command(path, "intake", TENANT, "billing", str(event))
    receipts = []
    fixture = json.loads((HERE / "fixtures" / "billing.json").read_text(encoding="utf-8"))
    for payload in (fixture, dict(reversed(fixture.items()))):
        event.write_text(json.dumps(payload), encoding="utf-8")
        result = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=15)
        assert result.returncode == 0, result.stderr
        receipts.append(json.loads(result.stdout))
    assert receipts[0] == receipts[1]
    assert table_counts(path) == (1, 1, 1)
    imported = subprocess.run(
        cli_command(path, "import", TENANT, "billing"),
        cwd=HERE,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert imported.returncode == 0, imported.stderr
    report = json.loads(imported.stdout)
    assert (report["status"], report["pages"], report["applied"], report["replayed"]) == (
        "success",
        2,
        1,
        1,
    )
    assert table_counts(path) == (2, 2, 2)


def test_real_uvicorn_loopback_http(tmp_path):
    path = tmp_path / "ledger.db"
    logfile = tmp_path / "uvicorn.log"
    with logfile.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(
            cli_command(path, "serve", "--port", "0"),
            cwd=HERE,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                output = logfile.read_text(encoding="utf-8")
                assert proc.poll() is None, output
                address = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", output)
                if address:
                    break
                time.sleep(0.05)
            else:
                pytest.fail(f"Uvicorn did not start: {output}")
            payload = (HERE / "fixtures" / "billing.json").read_bytes()
            with httpx.Client(base_url=address[1], timeout=2, trust_env=False) as client:
                headers = {"Content-Type": "application/json"}
                first = client.post(f"{BASE}/events/billing", content=payload, headers=headers)
                assert first.status_code == 201
                replay = client.post(f"{BASE}/events/billing", content=payload, headers=headers)
                assert replay.status_code == 200
                assert replay.json() == first.json()
                imported = client.post(f"{BASE}/imports/crm")
                assert imported.status_code == 201
                report = imported.json()
                assert report["status"] == "success"
                assert report["pages"] >= 2
                assert client.get(f"{BASE}/reports/{report['id']}").json() == report
                assert client.get(f"/v1/tenants/tenant-b/reports/{report['id']}").status_code == 404
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
