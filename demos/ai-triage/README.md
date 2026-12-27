<!-- coderabbit-ai-generated:v1 -->

# Incident triage and reviewed work queue

A sustained partner webhook failure can leave support unsure who should investigate and why. This demo gives the Integration On Call reviewer a provisional diagnosis, the exact runbook passage behind it, and one local queue action to approve or deny. The sample reports synthetic HTTP 504s; it does not establish the actual root cause of an outage.

## How it works

```mermaid
flowchart LR
    I["Synthetic incident and expected revision"] --> R["LangGraph: exact topic lookup"]
    B["Versioned runbooks"] --> R
    R --> V["LangGraph: verify diagnosis and exact citation"]
    F["Authored provider response"] --> V
    V -->|"Missing, stale, conflicting or unsupported"| E["Store escalation for manual investigation"]
    V -->|"Grounded"| P["Store proposal and audit in SQLite"]
    P --> S["Operator inspects proposal and digest"]
    S --> A["First review of digest and current runbook bytes"]
    A -->|"Approve, then apply"| Q["Recheck current bytes and commit queue item plus audit"]
    A -->|"Deny"| D["Record denial"]
    Q -->|"Same apply after restart"| X["Return saved effect"]
```

- **Diagnosis:** The graph retrieves all rows for the incident's exact topic. The latest retrieved revision must equal the expected revision supplied by the incident. Different entries at that revision trigger escalation; older revisions are preserved as evidence. The finding and citation (runbook ID, revision, section, verbatim quote) must exactly match the current entry. Wrong types, extra fields or unsupported provider output cannot create a queue proposal. An invalid or unreadable input file fails the command.
- **Review:** `propose` records the incident, matched evidence, hashes of the runbook and provider files, and the structured decision. The first `review` binds one approve or deny decision to that exact proposal digest and checks the current bytes at the original runbook path. Repeating the identical recorded review returns the saved state without checking source freshness or adding an audit event. A subsequent first apply still checks the current runbook bytes. Neither command inserts a queue row. Escalation, denial, missing approval, a changed proposal, or a changed runbook file blocks a first apply. Even a same-revision edit or a formatting change changes the file digest.
- **Queue and audit:** `apply` commits the single synthetic queue row and its audit event together. Each command starts a new process; `show` reads saved state. Exact apply replay returns the original effect without another write, even if the runbook file is no longer available; that path never dispatches a new action. A conflicting review is rejected. The audit contains the saved proposal, review and enqueue transitions via their digest, decision and receipt; rejected commands return errors and do not add audit rows.

## Setup and tests

Start in `demos/ai-triage`. Use Python 3.14 and the [pinned dependency file](requirements.txt). Package installation needs access to a package index; the demo needs no network or credentials after installation.

POSIX shell:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
. .venv/bin/activate
```

Windows PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\Activate.ps1
```

If activation is unavailable, use the virtual environment's Python path from the test command in place of `python` below.

## Run and replay

Choose a new database filename for a clean scenario. Run these commands in the activated environment on either shell:

```text
python -m app --db triage.sqlite3 propose
python -m app --db triage.sqlite3 show
```

Inspect incident `INC-1042`, status `pending_review`, finding `partner_timeout`, and the exact **INT-07 revision 3 / Sustained HTTP 504** passage. Copy the displayed `proposal_digest` into a shell variable. On POSIX use `digest='PASTE_VALUE'`; on PowerShell use `$digest = 'PASTE_VALUE'`.

```text
python -m app --db triage.sqlite3 apply --digest $digest
python -m app --db triage.sqlite3 review --digest $digest --reviewer demo-oncall --decision approve
python -m app --db triage.sqlite3 show
python -m app --db triage.sqlite3 apply --digest $digest
python -m app --db triage.sqlite3 apply --digest $digest
python -m app --db triage.sqlite3 show
```

The first apply exits 2 with an approval error. After review, `show` still has no effect. Both subsequent applies return `queue:INC-1042`; the final audit contains `proposed`, `reviewed`, and `enqueued` once each. Use `--decision deny` instead of approve on a fresh database to stop the queue action. For stale evidence, keep the original database for inspection and use a fresh database with an updated incident and approved fixture corpus. Use the same `--runbooks PATH` before the subcommand throughout a custom run.

## Ownership, reuse and limits

The demo operator owns the local database and synthetic inputs; the named reviewer represents Integration On Call. Reviewer labels are inputs, not authentication. Use one incident per database and trusted local files; edit fixtures **between** commands. File freshness is sampled at first review and first apply, not synchronized with concurrent file editors. The ledger provides local consistency, not protection from someone who controls the database or files.

The verifier is a narrow adaptation of [the applied AI lab's `verify`](../applied-ai-evals/lab.py), retaining its exact citation and abstention pattern without importing its MCP transport or provider SDK. The review gate follows [billing recovery's digest check](../../demo-lab/billing/recovery.py); a single SQLite database replaces the separate receiver boundary. [Vector retrieval](../vector-retrieval/README.md) uses hand-authored vectors; this graph uses exact topic lookup with no vectors, embeddings or semantic ranking.

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:a0f46ba3a99e2623939cc4c1a91532fb458f4ccf17886dea90e276a1af78089a -->

The provider response is authored JSON. The demo verifies its match to fixture evidence; it does not measure model quality, infer a topic from free text or decide whether a runbook applies to live telemetry. The medium path uses no live provider, credentials, external queue, action budget or tool grants. See [CLAIMS.md](CLAIMS.md) for the evidence and validator handoff.

## Advanced: restart a scoped lookup

Use the same Windows or POSIX setup above. Run `python -m pytest -q tests advanced` from this directory. Use a new local SQLite filename per incident, one command at a time.

```text
python -m advanced start --db recovery.sqlite3 --principal unknown
python -m advanced start --db recovery.sqlite3
python -m advanced resume --db recovery.sqlite3 --provider advanced/bad_quote.json
python -m advanced resume --db recovery.sqlite3
python -m advanced resume --db recovery.sqlite3
python -m advanced resume --db recovery.sqlite3
python -m app --db recovery.sqlite3 show
```

The unknown principal exits 2 before calling MCP. The valid start reserves the only attempt, calls the local server and stops at `next: ["diagnose"]`. The substituted provider exits 2. Resume with the original inputs to verify the evidence and stop at `["handoff"]`. The next resume saves the proposal and returns an empty next list. Another resume exits 2. Compare checkpoint IDs and confirm attempts and calls remain one. Inspect the proposal in `show` and set the digest variable as above.

```text
python -m app --db recovery.sqlite3 apply --digest $digest
python -m app --db recovery.sqlite3 review --digest $digest --reviewer demo-oncall --decision approve
python -m app --db recovery.sqlite3 apply --digest $digest
python -m app --db recovery.sqlite3 apply --digest $digest
python -m app --db recovery.sqlite3 show
```

The first apply fails. Both later applies return the same receipt. The existing review and apply commands own the only queue effect.

### Architecture and recovery limits

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:80f42bb1aa72d59672cc91ad13427d75a27a62f4a873f20b387261433c5a3919 -->

- LangGraph uses SQLite checkpoints for lookup → diagnose → handoff. The [versioned policy](advanced/grants.json) allows one exact principal/tool/topic/runbook tuple. Principals and reviewers are synthetic labels. If any corpus row for the requested topic belongs to another runbook, lookup is denied before database creation or MCP dispatch. The client uses FastMCP over local memory streams and checks all returned rows against the complete topic before using the medium verifier. Medium preparation rereads the inputs. Advanced handoff checks the resulting proposal against the original runbook and provider hashes, incident, evidence and decision inside the ledger transaction. First medium review and first apply each call `require_current` to check the original runbook bytes.
- Resume requires identical request values and original resolved paths and bytes for incident, runbooks, provider and policy. Restore the original bytes after an accidental edit; for an intentional change use a new workspace after inspecting the old ledger. A successful start and two resumes finish normally. If lookup fails after the reservation commits but before lookup completes its checkpoint, the one attempt is spent. This includes a process exit before MCP dispatch: the reservation persists with no invocation, proposal or queue row. Repeated resume reports an exhausted budget, and start cannot reset it. This assumes trusted local files and database, with no concurrent writers.

<!-- /coderabbit-ai-generated:v1 -->
- Run `python -m advanced compare` to time proposal preparation on the same grounded and altered-quote fixtures. Seconds exclude interpreter startup, human review and apply. Attempts count MCP reservations; calls count server entries. The baseline uses direct retrieval. Model quality and paid-provider cost are unmeasured.

<!-- /coderabbit-ai-generated:v1 -->
