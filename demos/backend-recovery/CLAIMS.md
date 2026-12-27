<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:e5be2f063a0fd6c64c2d3b7a6aa015288d324ddad969b1d475ea2e9041b8d424 -->

# Validator handoff

Repair baseline: PR #91, `4608ecb4a921b2bec7bc37876f86cb16bde6a910`, stacked on PR #70. From repository root run `cd demos/backend-recovery`, then:

```sh
python -m unittest -v
python -m ruff check .
python -m ruff format --check .
```

Use Python 3.14 (Windows: substitute `py -3.14`) and Ruff 0.16.6 as in the [workflow](../../.github/workflows/validate-backend-recovery.yml). Each method in [test_recovery.Recovery](test_recovery.py) launches the [CLI](recovery.py) in fresh processes against temporary files. SQL checks use independent connections.

| Test | Evidence |
| --- | --- |
| test_boundaries | Exit 77 before dispatch, after reservation and after commit; spent attempt, stale/future/wrong replay, cancellation guards and reconciliation |
| test_ack | Exit after acknowledgment, exact canonical SQL rows, conflict after commit and stable inspection |
| test_decisions | Invalid schema/label, stale version, digest mismatch, conflicting proposal, approved cancellation |
| test_competing_decision_ids | Two fresh approval commands use the same version; only the first changes state. SQL and fresh inspect show both labels, the digest mismatch label and a repeated label. |
| test_legacy_audit_migration | Legacy audit rows survive two opens with null labels; the reserved operation and untouched destination pair still reconcile. |
| test_repeated_reconcile_preserves_uncertain_version | Two fresh reconciles with absent evidence both audit version 4; only the first advances the operation from dispatching at version 3. |
| test_early_cancel | Proposed cancellation blocks approval |
| test_refusal | Definitive refusal with zero rows; rejected cancellation blocked |
| test_damage | Deleted or changed receipt/effect, identity drift, blocked replay and unchanged damaged file |
| test_binding | Missing file, alternate path with same instance, substituted instance, restored proof on replay |
| test_exhaustion | Three spent reservations, blocked fourth, later intact SQL fixture still reconciles |
| test_reservation_rollback | Audit abort prevents reservation and I/O |
| test_late_audit | Ack audit abort rolls coordinator back; durable destination reconciles |
| test_destination_rollback | Ignored effect insert returns `unavailable` and leaves zero receipts and effects |
| test_distinct_operations | Same label under different identities produces separate effects |

## Case study evidence

| Scenario | Exact test names and coverage |
| --- | --- |
| [The destination committed, then the process died](case-study.html#commit-before-ack) | `test_boundaries`: process exits after destination commit; reconcile marks committed without another reservation or effect. |
| [The process stopped after reserving an attempt](case-study.html#stopped-after-reservation) | `test_boundaries`: reservation survives exit; stale, future or wrong digest replay is refused; replay at the fresh version proceeds. `test_repeated_reconcile_preserves_uncertain_version`: absent evidence preserves the spent attempt across both reconciles. |
| [The receipt is incomplete or the file changed](case-study.html#incomplete-or-changed-evidence) | `test_damage`: altered or missing rows block replay and the damaged file stays unchanged. `test_binding`: missing file, alternate path and substituted instance do not authorize a write; restored proof resolves uncertainty. |
| [All three attempts are spent](case-study.html#attempts-exhausted) | `test_exhaustion`: fourth attempt is refused, outcome remains uncertain, and a later intact SQL fixture still reconciles. |

For regressions use isolated environments with each demo's requirements.txt. Run `python -m pytest -q tests` in backend-ingestion and `python -m pytest -q tests advanced` in ai-triage. In a scratch Git checkout with the patch, root .venv (requirements-dev.txt and demo-lab/billing/requirements.txt) and locked lab dependencies, run `npm run govern` in demo-lab. That receipt covers local portfolio checks; only the dedicated suite exercises these recovery boundaries. Process exits simulate interruption, not power loss. See [scope and operator steps](README.md).

<!-- /coderabbit-ai-generated:v1 -->
