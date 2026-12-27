<!-- coderabbit-ai-generated:v1 -->

# Backend ingestion and reconciliation

This demo accepts synthetic billing and CRM events through FastAPI or a CLI. A single SQLite file stores receipts, local effects, one audit row per new event, provider read attempts and import reports. Python 3.14 is required. The demo has no provider credentials, remote mutations, or production data. Tenant labels partition queries; they are not authentication or access control.

## Run locally

From the repository root, change into `demos/backend-ingestion`. Use a new database path for a clean walkthrough. The parent directory of the database must exist.

### POSIX

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p .runtime
.venv/bin/python -m ingestion --db .runtime/demo.sqlite intake alpha billing fixtures/billing.json
.venv/bin/python -m ingestion --db .runtime/demo.sqlite intake alpha billing fixtures/billing.json
.venv/bin/python -m ingestion --db .runtime/demo.sqlite import alpha billing
.venv/bin/python -m ingestion --db .runtime/demo.sqlite serve
```

### Windows PowerShell

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
New-Item -ItemType Directory -Force .runtime | Out-Null
.venv\Scripts\python.exe -m ingestion --db .runtime/demo.sqlite intake alpha billing fixtures/billing.json
.venv\Scripts\python.exe -m ingestion --db .runtime/demo.sqlite intake alpha billing fixtures/billing.json
.venv\Scripts\python.exe -m ingestion --db .runtime/demo.sqlite import alpha billing
.venv\Scripts\python.exe -m ingestion --db .runtime/demo.sqlite serve
```

The first two commands that use the database run in separate Python processes and print the same receipt. The billing import reports two completed pages, one new event and one replay on a fresh walkthrough database. The server binds to `127.0.0.1:8765` by default; stop it with Ctrl+C. In a second terminal in this directory, use `curl` on POSIX or `curl.exe` in PowerShell:

```sh
curl -i -H "Content-Type: application/json" --data-binary "@fixtures/billing.json" http://127.0.0.1:8765/v1/tenants/alpha/events/billing
curl -X POST http://127.0.0.1:8765/v1/tenants/alpha/imports/crm
curl http://127.0.0.1:8765/v1/tenants/alpha/summary
```

The replay returns HTTP 200 with the saved receipt; a new delivery returns 201. Copy the CRM import's `id` and use `GET /v1/tenants/alpha/reports/{id}`. Changing `alpha` to a different tenant returns 404. The same report is available through `python -m ingestion --db .runtime/demo.sqlite report alpha RUN_ID` with the virtual environment interpreter. Run the suite with that interpreter using `python -m pytest -q tests`. See [CLAIMS.md](CLAIMS.md) for exact test names and what each transport verifies.

## Contracts and data flow

| Entry point | Behavior |
| --- | --- |
| `POST /v1/tenants/{tenant}/events/billing` | Accepts exactly `event_id`, `kind` (`invoice_issued` or `invoice_paid`), `currency` (three uppercase ASCII letters), and integer `amount_minor` (1 through 1 billion). |
| `POST /v1/tenants/{tenant}/events/crm` | Accepts exactly `event_id`, `kind: lifecycle_changed`, `contact_id` and `lifecycle` (`lead`, `salesqualifiedlead`, or `customer`). Stores an observation with normalized lifecycle. |
| `POST /v1/tenants/{tenant}/imports/{provider}` | Reads authored fixture pages and creates a report; HTTP 201 describes creation of the report. Check its `status` for the import outcome. The CLI prints the report and exits nonzero for partial or failed imports. |
| `GET /v1/tenants/{tenant}/reports/{id}` | Reads the report and attempt evidence in one SQL snapshot, scoped to the tenant label. |
| `GET /v1/tenants/{tenant}/summary` | SQL aggregates committed effects by provider, kind and currency. CRM rows have null currency and money total. Billing values are minor units per group, never a balance or cross-currency total. |

IDs, tenant labels and cursors use 1–64 ASCII letters, digits, underscores or hyphens. Extra fields, boolean amounts and string amounts are rejected. The receipt identity is `(tenant, provider, event_id)`. Validated members are compared after key sorting, so object member order does not affect replay. A changed valid payload returns 409 and never overwrites the saved event, effect or audit. An import records the conflict in its own report and stops.

`create_app(db_path)` takes an explicit file path. Both entry points share the ledger. SQLite acquires its writer lock before reading the receipt; a new receipt, effect, audit and the import's applied counter commit together. Replay increments only the import's replay counter, when applicable. The audit records the time and originating import ID, if any. Provider I/O happens outside event transactions.

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:bd4fdf2e442ba7ea46369759902be4d82afd06d757d829a6f00b28f6009b4eca -->

Provider reads use HTTPX `MockTransport` and [authored fixtures](fixtures/pages.json). The synthetic `provider.invalid` origin never goes to the network in the demo. Each page supplies `events` (up to 50 entries) and `next_cursor` (a token or null). Invalid page contracts, invalid events and repeated cursors reject the page before applying any of its events. After the page contract and cursor checks pass, every entry is validated. If any entry fails its event schema, the report counts only those failures as `rejected` and withholds all valid siblings on that page without counting them as rejected. Invalid JSON, invalid page contracts, and repeated cursors contribute zero event rejections. The five-page limit commits the fifth valid page before stopping if another page is advertised.

There are at most three read attempts per page, each with a 0.75-second HTTPX timeout setting. Timeouts, transport failures and HTTP 429/500/502/503/504 retry. Computed backoff starts at 100 ms, doubles and is capped at one second. On a retryable response, a `Retry-After` header containing only ASCII digits is read as delta seconds. Zero and one are honored exactly when the attempt budget allows a retry. Any larger delta stops the import with `retry_after_exceeds_cap` in the attempt and run report, without sleeping, issuing another request or incrementing `retries` for that decision. Date and malformed values use computed backoff. Other statuses (including redirects) and contract errors do not retry. Attempt outcomes, reasons and delays persist; the mock proves timeout handling via exceptions and does not model real provider timing.

## Operator recovery and limits

Opening a database from the original demo adds the nullable `rejected` column in place and preserves existing ledger data. Existing reports show `rejected: null` because historical counts cannot be reconstructed. New reports start at zero and persist the final count together with the terminal status and error.

- Inspect the tenant's saved report and its attempt outcomes. `pages` counts fully processed pages; `applied` and `replayed` count committed event outcomes, including events earlier on a page that later hits a conflict. `retries` counts persisted retry decisions. `success` means the last page ended normally; after an error, `partial` means a page or valid event was processed before the stop, otherwise the status is `failure`.
- After a later failure, earlier per-event commits remain visible in the summary. Correct the fixture or resolve the source conflict before rerunning from page one using the same tenant, provider, and IDs. Already committed payloads replay without a second effect. Send corrections as new events with fresh IDs. No cursor checkpoint or automatic resume is provided.
- A process killed mid-import can leave a `running` report. Once you establish the old process is stopped, start a fresh import and retain the old report as evidence. If SQLite is unavailable even for report finalization, the operation returns an error; inspect storage or locks before retrying with the same IDs. SQLite uses a five-second connection lock timeout. Keep the server on loopback and retain the DB file for restart verification.
- Effects are append-only synthetic invoice and lifecycle observations, with no invoice state machine, remote write, source watermark, currency conversion, or out-of-order lifecycle adjudication. This is a local fixture demonstration with no authentication, rate limits for callers, retention policy, or production deployment claims.

<!-- /coderabbit-ai-generated:v1 -->

## Reuse and ownership

- [MongoDB invoice ledger](../mongodb/ledger.py): adapted its exact invoice fields, integer rules, and currency/kind grouping; added provider to the identity in SQLite. No MongoDB adapter.
- [CRM contracts lab](../crm-contracts/lab.mjs): adapted lifecycle normalization and cursor guards. Its process-local receipts and destination write workflow stay with that demo.
- [.NET reconciliation](../dotnet-reconciliation/Consumer/InvoiceStore.cs): adapted writer lock before lookup and atomic effect/receipt pattern; this demo adds audit and import counters to the transaction.
- [Billing recovery](../../demo-lab/billing/recovery.py): retains ownership of approval and uncertain external write recovery; this demo performs local effects only.
- [FastAPI balance demo](../fastapi/app.py): independent endpoint with a different contract; this demo uses its own app factory and schemas.
