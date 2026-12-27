<!-- coderabbit-ai-generated:v1 -->

# Claims and validator handoff

Run from `demos/ai-triage` with the Python 3.14 environment in the [README](README.md). Evidence covers the synthetic fixtures and the tested checkout only. The implementation was tested as a working tree based on PR #70 head `80c72514f9f4fff8e4452a54fea71cefc30f9e01`. Rerun these checks on the candidate revision after changes; earlier results do not establish acceptance for a new revision.

| README behavior | Exact check | Evidence scope |
| --- | --- | --- |
| A real graph retrieves the incident topic, preserves its versioned evidence, and produces a strict diagnosis with exact provenance. | `python -m pytest -q tests/test_triage.py::test_graph_returns_strict_diagnosis_with_exact_source` | Authored HTTP 504 incident; exact topic filtering excludes the unrelated row. Validates finding, clause identity, quote, and byte hashes. |
| An invalid citation type, extra field, altered quote, wrong identity, or unsupported finding cannot become a queue proposal. | `python -m pytest -q tests/test_triage.py::test_graph_rejects_inexact_or_invalid_citation tests/test_triage.py::test_graph_rejects_finding_not_supported_by_exact_citation` | Mutated JSON fixture responses; no provider call or free text reasoning. |
| Missing, old, superseded, or conflicting evidence triggers escalation that cannot be approved or applied. | `python -m pytest -q tests/test_triage.py::test_graph_escalation_cannot_be_reviewed_or_written` | Four fixture variants run through the normal CLI. |
| No queue row without approval; denial blocks apply; a modified reviewed proposal is refused. | `python -m pytest -q tests/test_triage.py::test_write_requires_approval tests/test_triage.py::test_modified_reviewed_proposal_cannot_write` | Independent CLI processes and a direct SQLite mutation to simulate a changed proposal. |
| The first review and first apply both require the original runbook bytes, even if the revision is unchanged. | `python -m pytest -q tests/test_triage.py::test_stale_bytes_block_review_or_first_write tests/test_triage.py::test_alternate_copy_cannot_bypass_current_source_check` | Edits between commands, including same-revision edits; another file cannot substitute for the original source. No concurrent source writer. |
| Repeating an identical recorded review returns saved state after a source edit, creates no queue effect, and leaves first apply subject to freshness checks. | `python -m pytest -q tests/test_triage.py::test_identical_review_replay_after_source_change_does_not_authorize_apply` | Real CLI processes, same-revision source edit, unchanged saved review and audit, rejected first apply and an empty queue. |
| The default proposal and review persist across processes; one approval permits one effect; conflicting reviews are rejected; exact replay and audit agree. | `python -m pytest -q tests/test_triage.py::test_restart_exact_replay_and_audit` and the README's **Run and replay** commands | Real CLI entry point, fresh SQLite database, saved effect after process restart and source removal, and direct SQL row count. No remote delivery. |
| The queue write and audit event commit together. | `python -m pytest -q tests/test_triage.py::test_queue_rolls_back_if_audit_cannot_be_written` | A SQLite trigger forces the audit insert to fail. The queue remains empty and the previously approved proposal can be retried. |
| The walkthrough uses authored inputs, starts no service and needs no provider credentials at runtime. | `python -m pytest -q` and the README **Run and replay** commands in an environment without provider credentials; inspect [the fixture and tracing wrapper](app/triage.py). | Local execution and wiring only. Windows instructions are provided; validation ran on Linux. |

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:a17a993c7f6bc82adacfd420940121d015319d0319b5406fa489ecb63dabc18f -->

For handoff, record `git rev-parse HEAD`, any dirty inputs, the OS and Python version, and the pytest pass/fail/skip totals. Use a fresh SQLite file for the walkthrough and preserve the initial proposal, saved review, both apply outputs, and final `show`. Compare the proposal digest and effect ID across commands, and check the three ordered audit events. Treat changes to code, fixtures, dependencies or instructions as reasons to rerun the affected evidence.

## Advanced evidence

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:db4a98b5c916e12aabd0b145decae7b03424f9f0f98e46cbf78041dc6b7c839c -->

Historical hosted CI for PR #87 at `a249df4711247acdbdd9f2098368cb4770d469b5`: [run 52006306833](https://github.com/Frosty9810/enterprise-automation-portfolio/actions/runs/52006306833) passed the original 23 medium and 9 advanced tests. The [Ubuntu job](https://github.com/Frosty9810/enterprise-automation-portfolio/actions/runs/52006306833/job/160797981284) reported 32 passed in 73.14s; the [Windows job](https://github.com/Frosty9810/enterprise-automation-portfolio/actions/runs/52006306833/job/160797981081) reported 32 passed in 63.38s. These results predate the two regression tests below.

Run `python -m pytest -q tests advanced`. In [test_recovery.py](advanced/test_recovery.py):

- `test_cli_restart_and_replay` checks successful start plus two resumes in separate processes, saved checkpoint IDs, terminal rejection, required approval, one server call and one queue row after replay.
- `test_denied_before_call` checks invalid request fields. `test_same_topic_ungranted_runbook_denied_before_db_or_call` keeps the granted request and adds a same-topic row with another runbook ID. It checks the scope error, absence of a database and no MCP dispatch.
- `test_process_exit_after_reservation_spends_budget` exits a bounded child process via `os._exit` at `recovery.call`, after reservation commit and before MCP dispatch or completion of the lookup checkpoint. Direct SQL checks one persisted reservation and zero invocation, proposal and queue rows. Two resumes fail with budget exhaustion even across a rejected start.
- `test_invalid_result_spends_budget` alters real returned evidence and checks two retries cannot spend again. `test_changed_inputs` checks missing state, path substitution and byte edits including policy and source. `test_stale_revision` checks escalation.

<!-- /coderabbit-ai-generated:v1 -->

After the [walkthrough](README.md#advanced-restart-a-scoped-lookup), inspect `SELECT * FROM reservation;`, `SELECT * FROM invocation;`, `SELECT checkpoint_id FROM checkpoints;`, `SELECT * FROM audit ORDER BY seq;` and `SELECT * FROM queue;` in the same database. Expect one reservation, one invocation, all three printed checkpoint IDs, three ledger events and one effect. Compare labelled statuses and measured seconds with `python -m advanced compare`; these two synthetic examples establish no performance guarantee, model quality or paid cost.

<!-- /coderabbit-ai-generated:v1 -->
