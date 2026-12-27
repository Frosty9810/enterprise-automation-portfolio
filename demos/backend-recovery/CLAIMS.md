<!-- coderabbit-ai-generated:v1 -->

# Validator handoff

Base: PR #70, `0be72728574445739a1ac0019beb4c1d0e485c85`. From repository root run `cd demos/backend-recovery`, then:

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
| test_early_cancel | Proposed cancellation blocks approval |
| test_refusal | Definitive refusal with zero rows; rejected cancellation blocked |
| test_damage | Deleted or changed receipt/effect, identity drift, blocked replay and unchanged damaged file |
| test_binding | Missing file, alternate path with same instance, substituted instance, restored proof on replay |
| test_exhaustion | Three spent reservations, blocked fourth, later intact SQL fixture still reconciles |
| test_reservation_rollback | Audit abort prevents reservation and I/O |
| test_late_audit | Ack audit abort rolls coordinator back; durable destination reconciles |
| test_destination_rollback | Silently ignored effect insert rolls receipt back |
| test_distinct_operations | Same label under different identities produces separate effects |

For regressions use isolated environments with each demo's requirements.txt. Run `python -m pytest -q tests` in backend-ingestion and `python -m pytest -q tests advanced` in ai-triage. In a scratch Git checkout with the patch, root .venv (requirements-dev.txt and demo-lab/billing/requirements.txt) and locked lab dependencies, run `npm run govern` in demo-lab. That receipt covers local portfolio checks; only the dedicated suite exercises these recovery boundaries. Process exits simulate interruption, not power loss. See [scope and operator steps](README.md).
