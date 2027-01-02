# Agency onboarding with an approval gate

Turn a public organization record into a reviewed internal handoff. The demo uses five actual U.S. Treasury agency records as its organization directory. Each booking ID and approval is a local scenario event. The PostgreSQL CRM receipt is the final effect in this environment.

The portfolio question is whether an operator can stop a queued handoff and recover an interrupted run without creating a second CRM record.

```mermaid
flowchart LR
    A[Treasury agency snapshot] --> B[Create booking case]
    B --> C{Local operator decision}
    C -->|Hold| H[Keep case available for review]
    C -->|Approve| D[n8n queues handoff]
    D --> E[Recheck approval and source]
    E -->|Approved| F[Save one local CRM receipt]
    E -->|Held| H
    F --> G[Replay returns saved receipt]
```

## Data and operating scope

The [source manifest](data/SOURCE.json) records the exact [Treasury reference API](https://api.usaspending.gov/api/v2/references/toptier_agencies/?format=json), UTC retrieval on **2026-12-28 at 09:48:17**, source response hash and row count, selected codes and fields, and the SHA-256 of the committed projection. The fetch returned 111 agency entries. This demo preserves the top-tier code, agency name and abbreviation for five selected federal agencies. Source credit goes to the U.S. Department of the Treasury, Bureau of the Fiscal Service, USAspending.gov. The [Treasury reuse policy](https://www.usaspending.gov/about?section=data-quality) permits reuse subject to its third-party data limitations. The projection contains only the named agency reference fields.

The server loads and verifies the local snapshot at startup. The source hash belongs to the case at intake. If a restart loads a changed projection, the old case remains readable and the operator can place it on hold. Continuing unresolved work requires a new case after a fresh source review. Completed receipts remain available to replay. The server binds to loopback and assumes a trusted local operator. Its approval is a scenario decision for an internal draft. Featuring a real agency here carries no claim about participation, contact permission, booked meetings or payments.

## Run the complete demo

From this directory, use Python 3.14, Docker Compose, and Node 24. The repository lock pins the native n8n CLI.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --wait
export DATABASE_URL=postgresql://demo:demo@127.0.0.1:55433/onboarding
python source.py
python -m pytest -q -ra
npm ci --prefix ../../demo-lab --no-audit --no-fund
python n8n_smoke.py --n8n ../../demo-lab/node_modules/n8n/bin/n8n
```

The smoke harness drives the native n8n HTTP Request nodes over loopback. It holds one booking and verifies zero effects. It approves another, runs n8n, then restarts the loopback server and runs native n8n again using a fresh profile. It compares the HTTP receipt and checks the durable queue and CRM row counts directly in PostgreSQL. Expect two native executions, one outbox row, one local CRM receipt, and zero held effects.

### Inspect or recover a case

Start a server with `python server.py --port 8012`. Each POST accepts an exact JSON object with string values.

| Operation | Endpoint | Input or result |
| --- | --- | --- |
| Intake | `POST /cases` | `{"booking_id":"lab-01","agency_code":"012"}` |
| Review | `POST /review` | `{"booking_id":"lab-01","decision":"approve"}` or decision `hold` |
| Stage handoff | `POST /enqueue` | `{"booking_id":"lab-01"}` |
| Deliver local receipt | `POST /deliver` | `{"booking_id":"lab-01"}` |
| Inspect | `GET /cases/lab-01` | Current decision, pinned source identity, queue status and saved receipt |

If a handoff stops, inspect the case. A queued, currently approved case can resume by replaying the same workflow. If a hold wins the review race, delivery returns a conflict and the queue remains available. A delivered case returns its saved receipt. A booking ID cannot be reassigned to another organization. The pending decision is current state, and the receipt records a completed handoff.

Run `python source.py --check-fresh` before using the directory as current reference data. A verified snapshot is current from its UTC capture time until it reaches 90 days old. Historical replay with `python source.py` remains available after that deadline.

A refresh sends one direct request, allows 1,000,000 response bytes and refuses redirects. For an unknown response length, exhausting the byte allowance aborts the refresh. Attempts for this Treasury source must start at least 60 seconds apart across output directories under the same OS account. A failed request consumes that interval. The refresh lock and attempt timestamp live under `~/.cache/enterprise-automation-portfolio/treasury-refresh/`. If a process dies mid-refresh, confirm it has exited before removing its empty `active` directory. Keep `last-attempt` to preserve the cooldown. The committed capture predates this local enforcement. A populated refresh destination must identify this Treasury query and its policy. Legacy archives without a policy can be verified offline. Use a new empty directory for a new capture, such as `python source.py --refresh --directory new-data`, then review and promote its matched pair.

To refresh explicitly, run `python source.py --refresh` before restarting the server. Commit both snapshot files together if intentionally updating the recorded evidence. If the bytes and manifest disagree, restore a matched pair before continuing. `docker compose down -v` resets the disposable demo database and removes its workflow history.

See [CLAIMS.md](CLAIMS.md) for the source and test boundaries.
