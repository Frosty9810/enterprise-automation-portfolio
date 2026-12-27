"""Synthetic FastAPI event intake, SQLite ledger, and paginated reconciliation."""

import argparse
import json
import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

TOKEN = r"^[A-Za-z0-9_-]{1,64}$"
Token = Annotated[str, StringConstraints(pattern=TOKEN)]
Provider = Literal["billing", "crm"]
MAX_PAGES = 5
MAX_ATTEMPTS = 3
TIMEOUT = 0.75
BACKOFF_CAP_MS = 1000
RETRYABLE = {429, 500, 502, 503, 504}
HERE = Path(__file__).resolve().parent

# Lifecycle mapping adapted from demos/crm-contracts/lab.mjs.
LIFECYCLE = {"lead": "prospect", "salesqualifiedlead": "qualified", "customer": "customer"}


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


# Integer bounds, currency and invoice kinds adapted from demos/mongodb/ledger.py.
class BillingEvent(Contract):
    event_id: Token
    kind: Literal["invoice_issued", "invoice_paid"]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    amount_minor: Annotated[int, Field(strict=True, ge=1, le=1_000_000_000)]


class CRMEvent(Contract):
    event_id: Token
    kind: Literal["lifecycle_changed"]
    contact_id: Token
    lifecycle: Literal["lead", "salesqualifiedlead", "customer"]


Event = BillingEvent | CRMEvent
SCHEMAS = {"billing": BillingEvent, "crm": CRMEvent}


class Page(Contract):
    events: Annotated[list[object], Field(max_length=50)]
    next_cursor: Token | None


class ImportFailure(Exception):
    """Stable, non-payload diagnostic for a stopped import."""


class EventConflict(Exception):
    """The provider event already has a different payload for this tenant."""


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path).resolve()
        with closing(self.connect()) as db:
            db.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
        with self.write() as db:
            # Original databases cannot reconstruct historical schema failures.
            if "rejected" not in {row["name"] for row in db.execute("PRAGMA table_info(runs)")}:
                db.execute("ALTER TABLE runs ADD COLUMN rejected INTEGER CHECK (rejected >= 0)")

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        # Acquire the writer lock before checking receipts, as in .NET InvoiceStore.
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def start_run(self, tenant: str, provider: Provider) -> str:
        run_id = uuid4().hex
        with self.write() as db:
            db.execute(
                "INSERT INTO runs(id,tenant,provider,rejected) VALUES (?,?,?,0)",
                (run_id, tenant, provider),
            )
        return run_id

    def apply(
        self, tenant: str, provider: Provider, event: Event, run_id: str | None = None
    ) -> tuple[dict, bool]:
        if not isinstance(event, SCHEMAS[provider]):
            raise ValueError("event schema does not match provider")
        payload = json.dumps(event.model_dump(), sort_keys=True, separators=(",", ":"))
        identity = (tenant, provider, event.event_id)
        conflict = False
        with self.write() as db:
            if (
                run_id is not None
                and db.execute(
                    "SELECT 1 FROM runs WHERE id=? AND tenant=? AND provider=? AND status='running'",
                    (run_id, tenant, provider),
                ).fetchone()
                is None
            ):
                raise ValueError("run must be active for this tenant and provider")
            prior = db.execute(
                "SELECT payload,receipt_id FROM receipts WHERE tenant=? AND provider=? AND event_id=?",
                identity,
            ).fetchone()
            if prior is None:
                receipt_id = uuid4().hex
                db.execute(
                    "INSERT INTO receipts VALUES (?,?,?,?,?)", (*identity, payload, receipt_id)
                )
                if isinstance(event, BillingEvent):
                    effect = (None, None, event.currency, event.amount_minor)
                else:
                    effect = (event.contact_id, LIFECYCLE[event.lifecycle], None, None)
                db.execute(
                    "INSERT INTO effects VALUES (?,?,?,?,?,?)", (receipt_id, event.kind, *effect)
                )
                db.execute(
                    "INSERT INTO audit(receipt_id,run_id) VALUES (?,?)", (receipt_id, run_id)
                )
                if run_id is not None:
                    db.execute("UPDATE runs SET applied=applied+1 WHERE id=?", (run_id,))
            else:
                receipt_id = prior["receipt_id"]
                conflict = prior["payload"] != payload
                if run_id is not None:
                    if conflict:
                        db.execute("UPDATE runs SET conflicts=conflicts+1 WHERE id=?", (run_id,))
                    else:
                        db.execute("UPDATE runs SET replayed=replayed+1 WHERE id=?", (run_id,))
        if conflict:
            raise EventConflict
        return dict(
            tenant=tenant, provider=provider, event_id=event.event_id, receipt_id=receipt_id
        ), prior is not None

    def record_attempt(
        self,
        run_id: str,
        page: int,
        attempt: int,
        outcome: str,
        status: int | None,
        reason: str | None,
        delay_ms: int,
    ) -> None:
        with self.write() as db:
            db.execute(
                "INSERT INTO attempts VALUES (?,?,?,?,?,?,?)",
                (run_id, page, attempt, outcome, status, reason, delay_ms),
            )
            if outcome == "retry":
                db.execute("UPDATE runs SET retries=retries+1 WHERE id=?", (run_id,))

    def complete_page(self, run_id: str) -> None:
        with self.write() as db:
            db.execute("UPDATE runs SET pages=pages+1 WHERE id=?", (run_id,))

    def finish(self, run_id: str, error: str | None, rejected: int = 0) -> None:
        with self.write() as db:
            db.execute(
                """UPDATE runs SET error=?, rejected=?, status=CASE
                       WHEN ? IS NULL THEN 'success'
                       WHEN applied+replayed+pages>0 THEN 'partial'
                       ELSE 'failure' END WHERE id=?""",
                (error, rejected, error, run_id),
            )

    def report(self, tenant: str, run_id: str) -> dict | None:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            run = db.execute(
                "SELECT * FROM runs WHERE tenant=? AND id=?", (tenant, run_id)
            ).fetchone()
            if run is None:
                return None
            attempts = db.execute(
                """SELECT page,attempt,outcome,status_code,reason,delay_ms FROM attempts
                   WHERE run_id=? ORDER BY page,attempt""",
                (run_id,),
            )
            return dict(run, attempts=[dict(row) for row in attempts])

    def summary(self, tenant: str) -> list[dict]:
        with closing(self.connect()) as db:
            return [
                dict(row)
                for row in db.execute(
                    """SELECT r.provider,e.kind,e.currency,COUNT(*) AS count,
                              SUM(e.amount_minor) AS total_minor
                       FROM effects e JOIN receipts r USING(receipt_id)
                       WHERE r.tenant=? GROUP BY r.provider,e.kind,e.currency
                       ORDER BY r.provider,e.kind,e.currency""",
                    (tenant,),
                )
            ]


def retry_delay(attempt: int, retry_after: str | None) -> int | None:
    # None means the provider asks us to wait longer than we can.
    if retry_after is not None and re.fullmatch(r"[0-9]+", retry_after):
        seconds = retry_after.lstrip("0")
        if not seconds:
            return 0
        if seconds == "1":
            return 1000
        return None
    return min(BACKOFF_CAP_MS, 100 * 2 ** (attempt - 1))


def read_page(
    store: Store,
    client: httpx.Client,
    run_id: str,
    tenant: str,
    provider: Provider,
    page: int,
    cursor: str | None,
    sleep: Callable[[float], None],
) -> httpx.Response:
    params = {"tenant": tenant}
    if cursor is not None:
        params["cursor"] = cursor
    for attempt in range(1, MAX_ATTEMPTS + 1):
        reply = None
        try:
            reply = client.get(f"/{provider}/events", params=params)
        except httpx.DecodingError as exc:
            store.record_attempt(run_id, page, attempt, "permanent", None, "decoding_error", 0)
            raise ImportFailure("invalid_page") from exc
        except httpx.TimeoutException:
            reason = "timeout"
        except httpx.TransportError:
            reason = "transport_error"
        else:
            if reply.status_code == 200:
                store.record_attempt(run_id, page, attempt, "ok", 200, None, 0)
                return reply
            if reply.status_code not in RETRYABLE:
                store.record_attempt(
                    run_id, page, attempt, "permanent", reply.status_code, "http", 0
                )
                raise ImportFailure("provider_http")
            reason = "http"
        status = None if reply is None else reply.status_code
        delay = retry_delay(attempt, None if reply is None else reply.headers.get("Retry-After"))
        if delay is None:
            reason = "retry_after_exceeds_cap"
            store.record_attempt(run_id, page, attempt, "permanent", status, reason, 0)
            raise ImportFailure(reason)
        if attempt == MAX_ATTEMPTS:
            store.record_attempt(run_id, page, attempt, "exhausted", status, reason, 0)
            raise ImportFailure("retries_exhausted")
        store.record_attempt(run_id, page, attempt, "retry", status, reason, delay)
        sleep(delay / 1000)
    raise AssertionError("retry budget must be positive")


def run_import(
    store: Store,
    tenant: str,
    provider: Provider,
    transport: httpx.MockTransport,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    if not isinstance(transport, httpx.MockTransport):
        raise TypeError("provider reads require MockTransport")
    run_id = store.start_run(tenant, provider)
    error = None
    rejected = 0
    cursor = None
    seen = set()
    try:
        with httpx.Client(
            base_url="https://provider.invalid",
            transport=transport,
            timeout=TIMEOUT,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            for number in range(1, MAX_PAGES + 1):
                response = read_page(store, client, run_id, tenant, provider, number, cursor, sleep)
                try:
                    page = Page.model_validate(response.json())
                except ValueError as exc:
                    raise ImportFailure("invalid_page") from exc
                cursor = page.next_cursor
                if cursor in seen:
                    raise ImportFailure("repeated_cursor")
                events = []
                for obj in page.events:
                    try:
                        events.append(SCHEMAS[provider].model_validate(obj))
                    except ValidationError:
                        rejected += 1
                if rejected:
                    raise ImportFailure("invalid_event")
                for event in events:
                    store.apply(tenant, provider, event, run_id)
                store.complete_page(run_id)
                if cursor is None:
                    break
                seen.add(cursor)
            else:
                raise ImportFailure("page_limit")
    except ImportFailure as exc:
        error = str(exc)
    except EventConflict:
        error = "conflict"
    except sqlite3.Error:
        error = "database_error"
    store.finish(run_id, error, rejected)
    return store.report(tenant, run_id)


def fixture_transport() -> httpx.MockTransport:
    pages = json.loads((HERE / "fixtures" / "pages.json").read_text(encoding="utf-8"))

    def handle(request: httpx.Request) -> httpx.Response:
        provider = request.url.path.split("/")[1]
        page = pages.get(provider, {}).get(request.url.params.get("cursor", "first"))
        if request.method != "GET" or request.url.path != f"/{provider}/events" or page is None:
            return httpx.Response(404)
        return httpx.Response(200, json=page)

    return httpx.MockTransport(handle)


def create_app(
    db_path: Path | str,
    *,
    transport: httpx.MockTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> FastAPI:
    store = Store(db_path)
    transport = fixture_transport() if transport is None else transport
    app = FastAPI(title="Synthetic event reconciliation", version="1.0")

    def intake(tenant: str, provider: Provider, event: Event, response: Response) -> dict:
        try:
            receipt, replayed = store.apply(tenant, provider, event)
        except EventConflict as exc:
            raise HTTPException(409, "event identity already has a different payload") from exc
        response.status_code = 200 if replayed else 201
        return receipt

    @app.post("/v1/tenants/{tenant}/events/billing", status_code=201, responses={200: {}, 409: {}})
    def billing(tenant: Token, event: BillingEvent, response: Response) -> dict:
        return intake(tenant, "billing", event, response)

    @app.post("/v1/tenants/{tenant}/events/crm", status_code=201, responses={200: {}, 409: {}})
    def crm(tenant: Token, event: CRMEvent, response: Response) -> dict:
        return intake(tenant, "crm", event, response)

    @app.post("/v1/tenants/{tenant}/imports/{provider}", status_code=201)
    def import_events(tenant: Token, provider: Provider) -> dict:
        return run_import(store, tenant, provider, transport, sleep)

    @app.get("/v1/tenants/{tenant}/reports/{run_id}")
    def report(tenant: Token, run_id: Token) -> dict:
        result = store.report(tenant, run_id)
        if result is None:
            raise HTTPException(404, "run not found")
        return result

    @app.get("/v1/tenants/{tenant}/summary")
    def summary(tenant: Token) -> list[dict]:
        return store.summary(tenant)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    for command in ("intake", "import", "report", "summary"):
        sub = commands.add_parser(command)
        sub.add_argument("tenant")
        if command in ("intake", "import"):
            sub.add_argument("provider", choices=SCHEMAS)
        if command == "intake":
            sub.add_argument("file", type=Path)
        if command == "report":
            sub.add_argument("run_id")
    args = parser.parse_args()
    if args.command == "serve":
        uvicorn.run(create_app(args.db), host="127.0.0.1", port=args.port)
        return
    if not re.fullmatch(TOKEN, args.tenant):
        parser.error("invalid tenant label")
    store = Store(args.db)
    try:
        if args.command == "intake":
            event = SCHEMAS[args.provider].model_validate_json(args.file.read_bytes())
            output, _ = store.apply(args.tenant, args.provider, event)
        elif args.command == "import":
            output = run_import(store, args.tenant, args.provider, fixture_transport())
        elif args.command == "report":
            output = store.report(args.tenant, args.run_id)
            if output is None:
                parser.exit(1, "run not found\n")
        else:
            output = store.summary(args.tenant)
    except (EventConflict, OSError, ValidationError, sqlite3.Error) as exc:
        parser.exit(1, f"{type(exc).__name__}\n")
    print(json.dumps(output, sort_keys=True))
    if args.command == "import" and output["status"] != "success":
        parser.exit(1)


if __name__ == "__main__":
    main()
