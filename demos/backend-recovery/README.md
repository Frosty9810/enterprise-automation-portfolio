<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:f8516dab3c3e9426d6fe0594e94c7fa5ba8983d3bb24167de0f4b3a02419e282 -->

# Backend recovery · one operation, two durable records

An operator sends a label to a downstream system. The process dies before it reports success. Sending again risks a duplicate; abandoning it risks losing work. The question is **did this specific request commit?** See the [static case study](case-study.html) and [validator handoff](CLAIMS.md).

## Three-minute walkthrough

Use Python 3.14 from the repository root, in a fresh directory as shown. Standard library only. Wait for each command to exit. The deliberate exit 77 simulates losing the acknowledgment.

POSIX:

```sh
mkdir recovery-run && cd recovery-run
tool=../demos/backend-recovery/recovery.py
python3.14 "$tool" init
digest=$(python3.14 "$tool" propose north desk job7 v1 green | python3.14 -c 'import json,sys; print(json.load(sys.stdin)["digest"])')
python3.14 "$tool" approve north desk job7 1 "$digest" --decision-id approve-1
RECOVERY_TEST_EXIT=after_commit python3.14 "$tool" dispatch north desk job7 2 "$digest" --decision-id dispatch-1
python3.14 "$tool" inspect north desk job7
python3.14 "$tool" reconcile north desk job7
python3.14 "$tool" inspect north desk job7
```

Windows PowerShell:

```powershell
mkdir recovery-run
Set-Location recovery-run
$tool = "../demos/backend-recovery/recovery.py"
py -3.14 $tool init
$digest = (py -3.14 $tool propose north desk job7 v1 green | ConvertFrom-Json).digest
py -3.14 $tool approve north desk job7 1 $digest --decision-id approve-1
$env:RECOVERY_TEST_EXIT = "after_commit"
try { py -3.14 $tool dispatch north desk job7 2 $digest --decision-id dispatch-1 } finally { Remove-Item Env:RECOVERY_TEST_EXIT }
py -3.14 $tool inspect north desk job7
py -3.14 $tool reconcile north desk job7
py -3.14 $tool inspect north desk job7
```

1. **Create and approve.** Inspect the proposal JSON if reviewing by hand. Identity is the ordered tenant/provider/operation_id triple. Each field and label takes 1–48 ASCII letters, digits, underscores or hyphens (use letters first for shell arguments). Only v1 is accepted. Compact sorted JSON including identity and version is hashed with SHA-256. A changed proposal returns `identity_conflict`.
2. **Interrupt.** Inspect shows dispatching at version 3, one attempt. The destination already holds the receipt and effect.
3. **Resolve.** Look for `reconciled_commit`, version 4 and still one attempt. Repeat in a fresh directory without the crash variable for `acknowledged_commit`.

## Architecture and guards

The CLI owns coordinator.db (intent, state, audit). The receiver function owns destination.db (instance UUID, request receipts and effects keyed by the same identity). Use the same working directory and, if customized, the same global `--destination PATH` before every action. Init creates both files explicitly. Proposal binds resolved path and instance. Each reservation commits with its audit before receiver access. The receiver checks again under its own lock and commits both rows together. Only then does a new coordinator transaction acknowledge. No coordinator transaction spans receiver I/O.

```mermaid
stateDiagram-v2
    [*] --> proposed: new v1 request
    proposed --> approved: approve
    proposed --> cancelled: cancel before reservation
    approved --> cancelled: cancel before reservation
    approved --> dispatching: dispatch / spend one
    dispatching --> committed: acknowledged pair or intact proof
    dispatching --> rejected: definitive REFUSE with neither row
    dispatching --> uncertain: no proof
    uncertain --> committed: intact proof even at limit
    uncertain --> dispatching: replay / absent and attempts below 3
```

Approve, cancel, dispatch and replay require `--decision-id` with a synthetic label using the same format as the operation labels. Use a fresh label for each decision you want to distinguish in the audit. It correlates events and refusals for a known operation, including `stale_version` and `digest_mismatch`, and does not identify an authenticated person. Reusing a label neither deduplicates commands nor bypasses checks; one command can also write multiple audit events with the same label. Inspect and reconcile need no label.

Operator state changes keep the same operation identity, state version and digest guards. Each transition increments version once. The first reconcile from dispatching with non-intact evidence moves the operation to uncertain and increments the version by one; a subsequent reconcile with unchanged evidence records an audit event without advancing the version. Terminal states have no outgoing edges. The receiver reserves label `REFUSE` for a synthetic definitive refusal after checking absence.

Opening a coordinator database from the original demo adds a nullable audit column on first use, including on the first inspect. This one-time update requires write access to the coordinator and leaves old audit decision IDs as `null`. Operations, spent reservations and destination data are preserved.

## Operator runbook

- Stop the predecessor. Inspect first. Read the JSON state even on exit 0; it reports command completion. Exit 1 means refusal, 2 usage or storage error. For storage errors preserve both files and inspect again after repair.
- For dispatching or uncertain run reconcile explicitly. `intact` requires exact identity, full request, digest and expected effect. A coincidentally matching label proves nothing. Intact receipt reconciliation needs no approval. Replay also checks for proof first and still requires a trace label on the command.
- `wrong_path`, `wrong_instance`, `unavailable` or `inconsistent`: preserve evidence, escalate to the destination owner and recover access to the original authoritative file. Never initialize a replacement or edit rows to unblock. Reconcile again.
- `absent`: only after confirming neither row exists and reviewing the original request, an operator may replay. Try the walkthrough with `after_reservation` instead: after reconcile at version 4 use `python3.14 "$tool" replay north desk job7 4 "$digest" --decision-id replay-1` or `py -3.14 $tool replay north desk job7 4 $digest --decision-id replay-1`. A replay that first discovers uncertainty returns `fresh_version_required`. On `stale_version` or `digest_mismatch` inspect and review again. Never automate retries.
- `budget_exhausted`: leave uncertain, escalate and reconcile only. No refunds, force decisions or cancellation after reservation. Before dispatch replace the approve verb with cancel and use a distinct label such as `--decision-id cancel-1` to withdraw a proposal.

## Ownership and alternatives

The operator owns approvals and replay; the destination owner maintains evidence. This is a trusted sequential local exercise with synthetic labels. One process runs both functions and terminates fully before another starts. No background worker, authentication, live API, distributed exactly-once guarantee or protection from malicious edits, deletion of both rows or rollback to an older same-instance snapshot.

[Ingestion](../backend-ingestion/README.md) provides the strict contract and durable receipt pattern. [Billing](../../demo-lab/billing/recovery.py) and its receiver/tests demonstrate intent and evidence for one invoice/Case. Here separate commits expose the crash window instead of holding a coordinator lock through the call. Prefer a single transaction for one database. A real remote destination would need durable operation lookup and idempotency; concurrent workers would additionally need fencing.

<!-- /coderabbit-ai-generated:v1 -->
