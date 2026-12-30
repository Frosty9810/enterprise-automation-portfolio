# Restartable analytics requests with LangGraph

A local data analyst wants a count or a daily breakdown of a historical earthquake catalog. This portfolio demo gives the analyst two bounded SQL tools and an inspectable approval flow. A wider daily report pauses before querying. The next process can inspect and resume it using a saved PostgreSQL checkpoint.

```mermaid
flowchart LR
    A[Strict request] --> B{Conditional route}
    B -->|Count| C[Read-only count tool]
    B -->|Daily, up to 7 days| D[Daily reporting subgraph]
    B -->|Daily, over 7 days| E[Persist interrupt for local review]
    E -->|Approve| D
    E -->|Deny| F[Close without query]
    D --> G[Read-only daily tool and empty days]
    C --> H[Result or operator status]
    G --> H
```

## Source and boundaries

This demo reuses the [verified January snapshot](../usgs-postgres/SOURCE.json) from the USGS Earthquake Catalog. It was retrieved on **2026-12-27 at 23:31:30 UTC** and contains seven events from the documented minimum magnitude and occurrence-date query. Credit: U.S. Geological Survey. USGS-produced data are in the U.S. public domain under the [USGS source policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits). The manifest binds the exact source URL, bytes and count. Refresh uses the explicit command in the [existing USGS runbook](../usgs-postgres/README.md). The normal demo and test suite use the committed bytes.

There is no model call in the measured path. State contains the requested interval, source hash, state version, path, review decision and bounded results. Tools accept dates and use fixed parameterized SELECT statements in a PostgreSQL read-only transaction with a statement timeout. A result requires the warehouse projection to match the verified catalog. A warehouse error or mismatch produces an operator status. The review is a trusted local decision and the thread ID is a replay key. The workflow assumes one operator resumes a thread at a time.

## Reproduce the walkthrough

Use Python 3.14 and Docker Compose from this directory.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --wait
export DATABASE_URL=postgresql://demo:demo@127.0.0.1:55434/analytics
python analytics.py prepare
python analytics.py start count 2025-01-01 2025-02-01
python analytics.py start daily 2025-01-01 2025-02-01
```

The count returns seven. The second command returns a thread ID, the approved query window, and a pending review with the pinned source. Copy the returned ID and run the next commands in fresh processes.

```sh
python analytics.py status THREAD_ID
python analytics.py resume THREAD_ID approve
python analytics.py status THREAD_ID
python -m pytest -q -ra
```

Approval returns a 31-day series totaling seven events. An empty day means zero rows in this catalog extract. Denial closes the run without a tool result. A completed run can still be inspected. Pending review refuses to resume against a different graph schema version or source hash. Start a fresh review when either changes.

If a query routes to an operator because the local warehouse changed or disappeared, inspect the indicated reason. Restore the verified warehouse in a disposable database, run `prepare`, and start a fresh run. `docker compose down -v` removes the demo database and its checkpoints. Checkpoint storage is thread-scoped memory. The state version check provides a clean refusal for a breaking revision. The local trace records node names and status for inspection.

## Interview walkthrough

Designed for an analyst or solutions engineer investigating a known source. Show the live count, then pause the month-long breakdown, reopen the process, review the bounded request, and verify the same source digest in the result. Describe the tradeoff: use a narrow tool contract and durable replay when evidence needs to be predictable. Demonstrated outcomes are the saved decision, recovered run, and exact matching report count. This is an AI-assisted local portfolio implementation with hosted checks. See [CLAIMS.md](CLAIMS.md) for evidence by behavior.
