"""Operate the synthetic RevenueOS lab over numeric loopback HTTP."""

import argparse
import json
import sys
import uuid
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

OBJECTS = ("Lead", "Opportunity", "Case")
OUTCOMES = ("success", "timeout_before", "timeout_after")
PROPOSAL_FIELDS = (
    "receiptId",
    "runId",
    "recordId",
    "before",
    "patch",
    "expectedRevision",
    "sourceHash",
    "reasons",
)


class OperatorError(RuntimeError):
    """A local response failed the operator contract."""


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OperatorError("The local lab must not redirect requests.")


class LocalLab:
    def __init__(self, port=5680):
        if type(port) is not int or not 1 <= port <= 65535:
            raise OperatorError("The loopback port must be an integer from 1 to 65535.")
        self.base = f"http://127.0.0.1:{port}/api/salesforce/"
        self.opener = build_opener(ProxyHandler({}), NoRedirects())

    def __call__(self, operation, body):
        if operation not in ("start", "state", "evaluate", "review", "execute", "reconcile"):
            raise OperatorError("Unsupported local operation.")
        url = self.base + operation
        headers = {
            "Content-Type": "application/json",
            "X-Demo-Client": "local-showcase",
        }
        data = json.dumps(body).encode("utf-8")
        if operation == "state":
            from urllib.parse import urlencode

            url += "?" + urlencode({"run": body["runId"]})
            data = None
        try:
            with self.opener.open(Request(url, data=data, headers=headers), timeout=10) as response:
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise OperatorError("The local response exceeded its size limit.")
            result = json.loads(raw)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, HTTPException) as error:
            raise OperatorError(
                "The local request failed. Inspect saved evidence before retrying."
            ) from error
        if not isinstance(result, dict):
            raise OperatorError("Expected a local JSON object.")
        return result


def require(condition, message):
    if not condition:
        raise OperatorError(message)


def json_value(value):
    """Detach returned evidence and reject non-finite, oversized or non-JSON values."""
    try:
        encoded = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
        require(len(encoded.encode("utf-8")) <= 1_000_000, "Local evidence is too large.")
        return json.loads(encoded)
    except (TypeError, ValueError, RecursionError) as error:
        raise OperatorError("Malformed local JSON evidence.") from error


def same_json(left, right):
    # Python treats True == 1; serialized JSON deliberately keeps their types distinct.
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False
    )


def validate_state(state, object_name, run_id=None):
    require(isinstance(state, dict), "Malformed local run.")
    require(
        isinstance(state.get("runId"), str)
        and state["runId"]
        and (run_id is None or state["runId"] == run_id),
        "The local run does not match the selected run.",
    )
    require(
        isinstance(state.get("orgId"), str)
        and bool(state["orgId"])
        and isinstance(state.get("sourceHash"), str)
        and len(state["sourceHash"]) == 64
        and all(character in "0123456789abcdef" for character in state["sourceHash"]),
        "Missing org or source policy binding.",
    )
    records = state.get("records")
    require(isinstance(records, list), "Missing authoritative records.")
    matches = [
        item for item in records if isinstance(item, dict) and item.get("object") == object_name
    ]
    require(len(matches) == 1, "Expected one selected authoritative record.")
    record = matches[0]
    require(
        isinstance(record.get("id"), str)
        and record["id"]
        and type(record.get("revision")) is int
        and record["revision"] >= 1
        and isinstance(record.get("data"), dict)
        and record.get("run") == state["runId"]
        and record["data"].get("id") == record["id"]
        and record["data"].get("object") == object_name,
        "Malformed authoritative record.",
    )
    return record


def verify_receipt(api, result, authority, proposal=None):
    result = json_value(result)
    run_id, record_id, object_name = (
        authority["runId"],
        authority["recordId"],
        authority["object"],
    )
    require(isinstance(result, dict), "Missing receipt response.")
    require(
        isinstance(result.get("receiptId"), str)
        and result["receiptId"]
        and result.get("runId") == run_id
        and result.get("recordId") == record_id
        and isinstance(result.get("before"), dict)
        and result["before"].get("object") == object_name,
        "The receipt identity does not match the selected record.",
    )
    require(
        type(result.get("expectedRevision")) is int
        and result["expectedRevision"] == authority["expectedRevision"]
        and result.get("sourceHash") == authority["sourceHash"]
        and same_json(result["before"], authority["before"])
        and isinstance(result.get("patch"), dict)
        and bool(result["patch"])
        and isinstance(result.get("reasons"), list)
        and bool(result["reasons"])
        and all(isinstance(reason, str) and reason for reason in result["reasons"]),
        "The proposal does not match its authoritative source and revision.",
    )
    if proposal is not None:
        require(
            all(
                field in result and same_json(result[field], proposal[field])
                for field in PROPOSAL_FIELDS
            ),
            "The original proposal changed; stop before another action.",
        )
    state = json_value(api("state", {"runId": run_id}))
    current_record = validate_state(state, object_name, run_id)
    require(
        state["orgId"] == authority["orgId"]
        and state["sourceHash"] == authority["sourceHash"]
        and current_record["id"] == record_id,
        "The saved run no longer matches the authoritative source.",
    )
    receipts = state.get("receipts")
    require(isinstance(receipts, list), "The saved receipts are missing.")
    saved = [
        row
        for row in receipts
        if isinstance(row, dict) and row.get("receiptId") == result["receiptId"]
    ]
    require(len(saved) == 1, "The saved receipt is missing or duplicated.")
    fields = (
        "runId",
        "recordId",
        "status",
        "before",
        "patch",
        "expectedRevision",
        "sourceHash",
        "reviewer",
        "attempts",
        "localEffects",
        "history",
        "reasons",
        "externalActions",
    )
    require(
        all(
            field in result and field in saved[0] and same_json(result[field], saved[0][field])
            for field in fields
        ),
        "The returned receipt differs from its saved evidence.",
    )
    require(
        type(result["externalActions"]) is int
        and result["externalActions"] == 0
        and type(result["localEffects"]) is int
        and result["localEffects"] in (0, 1)
        and type(result["attempts"]) is int
        and 0 <= result["attempts"] <= 2
        and (result["localEffects"] == 0 or result["attempts"] >= 1)
        and isinstance(result["history"], list)
        and bool(result["history"]),
        "Invalid local receipt measurements.",
    )
    if result["localEffects"] == 0 and result["status"] in (
        "pending_review",
        "reviewed",
        "retryable",
    ):
        require(
            current_record["revision"] == authority["expectedRevision"]
            and same_json(current_record["data"], authority["before"]),
            "The authoritative record changed; reevaluate before another action.",
        )
    return result


def run_operator(
    object_name="Case", approve_demo=False, outcome="success", port=5680, request=None
):
    """Start one fresh synthetic run and optionally perform explicit fixture approval."""
    require(object_name in OBJECTS, "Unknown Salesforce object.")
    require(type(approve_demo) is bool, "Approval must be explicit.")
    require(outcome in OUTCOMES, "Unknown local outcome.")
    api = request if request is not None else LocalLab(port)
    state = json_value(api("start", {"scenario": "normal"}))
    record = validate_state(state, object_name)
    run_id = state["runId"]
    authority = json_value(
        {
            "runId": run_id,
            "orgId": state["orgId"],
            "object": object_name,
            "recordId": record["id"],
            "expectedRevision": record["revision"],
            "sourceHash": state["sourceHash"],
            "before": record["data"],
        }
    )
    event = {
        "orgId": state["orgId"],
        "entityName": object_name,
        "recordId": record["id"],
        "transactionKey": str(uuid.uuid4()),
        "sequenceNumber": 1,
        "replayId": "python-local-fixture",
        "expectedRevision": record["revision"],
        "changeType": "UPDATE",
    }
    body = {"runId": run_id, "event": event}
    receipt = verify_receipt(api, api("evaluate", body), authority)
    receipt_id = receipt["receiptId"]
    proposal = json_value({field: receipt[field] for field in PROPOSAL_FIELDS})

    def checked(operation, payload):
        return verify_receipt(api, api(operation, payload), authority, proposal)

    require(
        receipt["status"] == "pending_review"
        and receipt["localEffects"] == 0
        and receipt["attempts"] == 0
        and receipt["reviewer"] is None,
        "The initial proposal must wait for review without an effect.",
    )
    replay = checked("evaluate", body)
    require(
        replay.get("replayed") is True
        and all(
            same_json(replay[field], receipt[field])
            for field in (
                "status",
                "reviewer",
                "history",
                "attempts",
                "localEffects",
                "externalActions",
            )
        ),
        "Proposal replay changed the saved outcome.",
    )
    checks = ["proposal_waits_for_review", "event_replay_reuses_receipt"]
    if approve_demo:
        lookup = {"receiptId": receipt_id}
        receipt = checked("review", {**lookup, "profile": "revops-reviewer"})
        require(
            receipt["status"] == "reviewed"
            and receipt["reviewer"] == "revops-reviewer"
            and receipt["localEffects"] == 0
            and receipt["attempts"] == 0,
            "Fixture approval must precede a local effect.",
        )
        checks.append("explicit_fixture_review_without_effect")
        previous_attempts = receipt["attempts"]
        receipt = checked("execute", {**lookup, "outcome": outcome})
        require(
            receipt["attempts"] == previous_attempts + 1
            and receipt["reviewer"] == "revops-reviewer",
            "Execution must record exactly one attempt under the original fixture review.",
        )
        if outcome == "timeout_after":
            require(
                receipt["status"] == "uncertain" and receipt["localEffects"] == 1,
                "The lost acknowledgement must preserve one uncertain effect.",
            )
            previous_attempts = receipt["attempts"]
            receipt = checked("reconcile", lookup)
            require(
                receipt["attempts"] == previous_attempts
                and receipt["reviewer"] == "revops-reviewer",
                "Reconciliation must preserve attempts and the original fixture reviewer.",
            )
            checks.append("uncertain_write_reconciled")
        elif outcome == "timeout_before":
            require(
                receipt["status"] == "retryable" and receipt["localEffects"] == 0,
                "Retry requires a confirmed failure before the write.",
            )
            previous_attempts = receipt["attempts"]
            receipt = checked("execute", {**lookup, "outcome": "success"})
            require(
                receipt["attempts"] == previous_attempts + 1
                and receipt["reviewer"] == "revops-reviewer",
                "Retry must record exactly one additional attempt under the fixture review.",
            )
            checks.append("confirmed_no_write_retried_once")
        require(
            receipt["status"] == "completed"
            and receipt["localEffects"] == 1
            and receipt["attempts"] == (2 if outcome == "timeout_before" else 1)
            and receipt["reviewer"] == "revops-reviewer",
            "Expected one completed local effect.",
        )
        replay = checked("execute", {**lookup, "outcome": "success"})
        require(
            replay.get("replayed") is True
            and all(
                same_json(replay[field], receipt[field])
                for field in (
                    "status",
                    "reviewer",
                    "history",
                    "attempts",
                    "localEffects",
                    "externalActions",
                )
            ),
            "Completed replay changed the saved outcome.",
        )
        checks.append("completed_replay_keeps_one_effect")
        receipt = replay
    return {
        "fixture": "synthetic local Salesforce",
        "object": object_name,
        "mode": "approved_demo" if approve_demo else "proposal_only",
        "status": receipt["status"],
        "attempts": receipt["attempts"],
        "localEffects": receipt["localEffects"],
        "checks": checks,
        "externalActions": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--object", dest="object_name", choices=OBJECTS, default="Case")
    parser.add_argument("--port", type=int, default=5680)
    parser.add_argument("--approve-demo", action="store_true")
    parser.add_argument("--outcome", choices=OUTCOMES, default="success")
    args = parser.parse_args()
    try:
        result = run_operator(**vars(args))
    except OperatorError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
