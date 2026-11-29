"""Operator safety checks independent of the local Salesforce business rules."""

import copy
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "salesforce_operator",
    ROOT / "integrations" / "salesforce-revenueos" / "revenueos_operator.py",
)
operator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(operator)


class FixtureAPI:
    def __init__(self):
        self.calls = []
        self.receipt = None
        self.source_hash = "a" * 64
        self.org_id = "org"
        self.record = {
            "run": "run",
            "id": "record",
            "object": "Case",
            "revision": 1,
            "data": {
                "id": "record",
                "object": "Case",
                "Name": "Synthetic sensitive fixture",
                "Priority": "Medium",
            },
        }

    def __call__(self, kind, body):
        self.calls.append((kind, copy.deepcopy(body)))
        if kind == "start":
            return self.state()
        if kind == "state":
            return self.state()
        if kind == "evaluate" and self.receipt is None:
            self.receipt = {
                "receiptId": "receipt",
                "runId": "run",
                "recordId": "record",
                "before": copy.deepcopy(self.record["data"]),
                "patch": {"Priority": "High"},
                "status": "pending_review",
                "expectedRevision": 1,
                "sourceHash": self.source_hash,
                "reviewer": None,
                "attempts": 0,
                "localEffects": 0,
                "history": [{"kind": "evaluated"}],
                "reasons": ["critical_service_escalation"],
                "externalActions": 0,
            }
            return copy.deepcopy(self.receipt)
        if kind == "evaluate" or (kind == "execute" and self.receipt["status"] == "completed"):
            return {**copy.deepcopy(self.receipt), "replayed": True}
        if kind == "review":
            self.receipt["status"] = "reviewed"
            self.receipt["reviewer"] = body["profile"]
        elif kind == "execute":
            self.receipt["attempts"] += 1
            outcome = body["outcome"]
            self.receipt["status"] = {
                "success": "completed",
                "timeout_after": "uncertain",
                "timeout_before": "retryable",
            }[outcome]
            self.receipt["localEffects"] = int(outcome != "timeout_before")
            if outcome != "timeout_before":
                self.record["data"].update(self.receipt["patch"])
                self.record["revision"] += 1
        elif kind == "reconcile":
            self.receipt["status"] = "completed"
        else:
            raise AssertionError(kind)
        self.receipt["history"].append({"kind": kind})
        return copy.deepcopy(self.receipt)

    def state(self):
        return {
            "runId": "run",
            "orgId": self.org_id,
            "sourceHash": self.source_hash,
            "records": [copy.deepcopy(self.record)],
            "receipts": [] if self.receipt is None else [copy.deepcopy(self.receipt)],
        }


class SalesforceOperatorTests(unittest.TestCase):
    def test_normal_cli_entrypoint_loads_without_shadowing_standard_library(self):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "integrations" / "salesforce-revenueos" / "revenueos_operator.py"),
                "--help",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--approve-demo", result.stdout)

    def test_default_plan_replays_exact_event_and_never_reviews_or_executes(self):
        api = FixtureAPI()
        result = operator.run_operator(request=api)
        self.assertEqual(result["mode"], "proposal_only")
        self.assertEqual(result["localEffects"], 0)
        self.assertEqual(
            [kind for kind, _ in api.calls],
            ["start", "evaluate", "state", "evaluate", "state"],
        )
        evaluations = [body for kind, body in api.calls if kind == "evaluate"]
        self.assertEqual(evaluations[0], evaluations[1])
        self.assertNotIn("record", str(result))
        self.assertNotIn("Synthetic sensitive fixture", str(result))

    def test_explicit_review_recovers_uncertainty_without_reexecuting_it(self):
        api = FixtureAPI()
        result = operator.run_operator(request=api, approve_demo=True, outcome="timeout_after")
        mutations = [kind for kind, _ in api.calls if kind in ("review", "execute", "reconcile")]
        self.assertEqual(mutations, ["review", "execute", "reconcile", "execute"])
        self.assertEqual(result["localEffects"], 1)
        self.assertEqual(result["attempts"], 1)

    def test_confirmed_no_write_can_retry_once(self):
        api = FixtureAPI()
        result = operator.run_operator(request=api, approve_demo=True, outcome="timeout_before")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["attempts"], 2)
        self.assertNotIn("reconcile", [kind for kind, _ in api.calls])

    def test_wrong_receipt_identity_stops_before_approval(self):
        for field, value in (
            ("runId", "foreign"),
            ("recordId", "foreign"),
            ("receiptId", "foreign"),
        ):
            with self.subTest(field=field):
                fixture = FixtureAPI()

                def api(kind, body):
                    result = fixture(kind, body)
                    return {**result, field: value} if kind == "evaluate" else result

                with self.assertRaises(operator.OperatorError):
                    operator.run_operator(request=api, approve_demo=True)
                self.assertNotIn("review", [kind for kind, _ in fixture.calls])

    def test_missing_saved_receipt_and_forged_counts_fail_closed(self):
        for missing in (True, False):
            fixture = FixtureAPI()

            def api(kind, body):
                result = fixture(kind, body)
                if missing and kind == "state":
                    result["receipts"] = []
                elif not missing and kind == "evaluate":
                    result["localEffects"] = 1
                return result

            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=api, approve_demo=True)
            self.assertNotIn("review", [kind for kind, _ in fixture.calls])

    def test_network_uncertainty_is_never_automatically_retried(self):
        fixture = FixtureAPI()

        def api(kind, body):
            result = fixture(kind, body)
            if kind == "execute":
                raise operator.OperatorError("Reply lost")
            return result

        with self.assertRaises(operator.OperatorError):
            operator.run_operator(request=api, approve_demo=True)
        self.assertEqual([kind for kind, _ in fixture.calls].count("execute"), 1)

    def test_initial_binding_rejects_matching_but_wrong_returned_and_saved_receipts(self):
        for field, value in (
            ("sourceHash", None),
            ("sourceHash", "b" * 64),
            ("expectedRevision", 999),
            ("expectedRevision", True),
            ("before", {"id": "record", "object": "Case", "Priority": "Low"}),
        ):
            with self.subTest(field=field, value=value):
                fixture = FixtureAPI()

                def api(kind, body):
                    result = fixture(kind, body)
                    if kind == "evaluate":
                        fixture.receipt[field] = copy.deepcopy(value)
                        result = copy.deepcopy(fixture.receipt)
                    return result

                with self.assertRaises(operator.OperatorError):
                    operator.run_operator(request=api, approve_demo=True)
                self.assertNotIn("review", [kind for kind, _ in fixture.calls])

    def test_immutable_proposal_changes_stop_at_replay_review_and_final_replay(self):
        for phase in ("proposal_replay", "review", "completed_replay"):
            for field, value in (
                ("patch", {"Priority": "Low"}),
                ("reasons", ["different_rule"]),
                ("sourceHash", "b" * 64),
                ("before", {"id": "record", "object": "Case", "Priority": "Low"}),
                ("expectedRevision", 999),
            ):
                with self.subTest(phase=phase, field=field):
                    fixture = FixtureAPI()

                    def api(kind, body):
                        result = fixture(kind, body)
                        selected = (
                            (
                                phase == "proposal_replay"
                                and kind == "evaluate"
                                and result.get("replayed")
                            )
                            or (phase == "review" and kind == "review")
                            or (
                                phase == "completed_replay"
                                and kind == "execute"
                                and result.get("replayed")
                            )
                        )
                        if selected:
                            fixture.receipt[field] = copy.deepcopy(value)
                            return {
                                **copy.deepcopy(fixture.receipt),
                                **({"replayed": True} if result.get("replayed") else {}),
                            }
                        return result

                    with self.assertRaises(operator.OperatorError):
                        operator.run_operator(request=api, approve_demo=True)
                    calls = [kind for kind, _ in fixture.calls]
                    if phase == "proposal_replay":
                        self.assertNotIn("review", calls)
                    elif phase == "review":
                        self.assertNotIn("execute", calls)
                    else:
                        self.assertEqual(fixture.receipt["localEffects"], 1)

    def test_in_place_alias_mutation_cannot_rewrite_frozen_proposal_or_history(self):
        for mutate_history in (False, True):
            fixture = FixtureAPI()

            def api(kind, body):
                result = fixture(kind, body)
                if kind == "evaluate" and result.get("replayed") and mutate_history:
                    fixture.receipt["history"].append({"kind": "forged"})
                if kind == "review" and not mutate_history:
                    fixture.receipt["patch"]["Priority"] = "Low"
                if kind not in ("start", "state"):
                    if result.get("replayed"):
                        fixture.receipt["replayed"] = True
                    return fixture.receipt
                return result

            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=api, approve_demo=True)
            self.assertNotIn("execute", [kind for kind, _ in fixture.calls])

    def test_authoritative_org_source_record_and_unwritten_snapshot_drift_stop_actions(self):
        for drift in ("org", "source", "record", "revision", "data"):
            fixture = FixtureAPI()

            def api(kind, body):
                result = fixture(kind, body)
                if kind == "review":
                    if drift == "org":
                        fixture.org_id = "foreign-org"
                    elif drift == "source":
                        fixture.source_hash = "b" * 64
                    elif drift == "record":
                        fixture.record["id"] = fixture.record["data"]["id"] = "foreign-record"
                    elif drift == "revision":
                        fixture.record["revision"] += 1
                    else:
                        fixture.record["data"]["Priority"] = "Low"
                return result

            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=api, approve_demo=True)
            self.assertNotIn("execute", [kind for kind, _ in fixture.calls])

    def test_completed_receipt_remains_historical_after_a_later_record_edit(self):
        fixture = FixtureAPI()

        def api(kind, body):
            result = fixture(kind, body)
            if kind == "execute" and result.get("replayed"):
                fixture.record["revision"] += 1
                fixture.record["data"]["Priority"] = "Low"
            return result

        result = operator.run_operator(request=api, approve_demo=True)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["localEffects"], 1)
        self.assertEqual(result["attempts"], 1)

    def test_non_finite_and_type_substitution_evidence_cannot_reach_review(self):
        for field, value in (
            ("localEffects", False),
            ("externalActions", False),
            ("attempts", False),
            ("patch", {"Priority": float("nan")}),
        ):
            fixture = FixtureAPI()

            def api(kind, body):
                result = fixture(kind, body)
                if kind == "evaluate":
                    fixture.receipt[field] = copy.deepcopy(value)
                    return copy.deepcopy(fixture.receipt)
                return result

            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=api, approve_demo=True)
            self.assertNotIn("review", [kind for kind, _ in fixture.calls])

    def test_review_cannot_consume_attempts_before_any_execution(self):
        for attempts in (1, 2):
            fixture = FixtureAPI()

            def api(kind, body):
                result = fixture(kind, body)
                if kind == "review":
                    fixture.receipt["attempts"] = attempts
                    return copy.deepcopy(fixture.receipt)
                return result

            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=api, approve_demo=True)
            self.assertNotIn("execute", [kind for kind, _ in fixture.calls])

    def test_each_new_execution_must_increment_attempts_exactly_once(self):
        for outcome, wrong_attempts, fail_on_retry, expected_calls in (
            ("success", 0, False, 1),
            ("success", 2, False, 1),
            ("timeout_after", 2, False, 1),
            ("timeout_before", 0, False, 1),
            ("timeout_before", 1, True, 2),
        ):
            with self.subTest(outcome=outcome, attempts=wrong_attempts, retry=fail_on_retry):
                fixture = FixtureAPI()

                def api(kind, body):
                    result = fixture(kind, body)
                    execution_calls = [call for call, _ in fixture.calls].count("execute")
                    if kind == "execute" and execution_calls == expected_calls:
                        fixture.receipt["attempts"] = wrong_attempts
                        return copy.deepcopy(fixture.receipt)
                    return result

                with self.assertRaises(operator.OperatorError):
                    operator.run_operator(request=api, approve_demo=True, outcome=outcome)
                calls = [kind for kind, _ in fixture.calls]
                self.assertEqual(calls.count("execute"), expected_calls)
                self.assertNotIn("reconcile", calls)

    def test_reconciliation_preserves_the_attempt_counter(self):
        fixture = FixtureAPI()

        def api(kind, body):
            result = fixture(kind, body)
            if kind == "reconcile":
                fixture.receipt["attempts"] = 2
                return copy.deepcopy(fixture.receipt)
            return result

        with self.assertRaises(operator.OperatorError):
            operator.run_operator(request=api, approve_demo=True, outcome="timeout_after")
        self.assertEqual([kind for kind, _ in fixture.calls].count("execute"), 1)

    def test_approved_transitions_retain_the_fixture_reviewer(self):
        for phase, outcome in (("execute", "success"), ("reconcile", "timeout_after")):
            fixture = FixtureAPI()

            def api(kind, body):
                result = fixture(kind, body)
                if kind == phase:
                    fixture.receipt["reviewer"] = "foreign-reviewer"
                    return copy.deepcopy(fixture.receipt)
                return result

            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=api, approve_demo=True, outcome=outcome)
            self.assertEqual([kind for kind, _ in fixture.calls].count("execute"), 1)

    def test_invalid_options_and_redirects_reject(self):
        for port in (0, 65536, True, "5680", "https://example.test"):
            with self.subTest(port=port):
                with self.assertRaises(operator.OperatorError):
                    operator.LocalLab(port)
        self.assertEqual(operator.LocalLab(5680).base, "http://127.0.0.1:5680/api/salesforce/")
        with self.assertRaises(operator.OperatorError):
            operator.NoRedirects().redirect_request(
                None, None, 302, "", {}, "https://outside.invalid"
            )
        for changes in ({"object_name": "Account"}, {"approve_demo": 1}):
            with self.assertRaises(operator.OperatorError):
                operator.run_operator(request=FixtureAPI(), **changes)


if __name__ == "__main__":
    unittest.main()
