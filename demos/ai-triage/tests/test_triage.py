"""Exercise the actual LangGraph and restart the SQL ledger through its CLI."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from app.triage import Diagnosis, Grounded, Incident, propose

DEMO = Path(__file__).resolve().parents[1]
FIXTURES = DEMO / "fixtures"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def runbooks(tmp_path):
    path = tmp_path / "runbooks.json"
    path.write_bytes((FIXTURES / "runbooks.json").read_bytes())
    return path


@pytest.fixture
def cli(tmp_path, runbooks):
    db = tmp_path / "triage.sqlite3"

    def run(*args, error=None, source=runbooks):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "app",
                "--db",
                str(db),
                "--runbooks",
                str(source),
                *args,
            ],
            cwd=DEMO,
            env={**os.environ, "PYTHONUTF8": "1", "LANGSMITH_TRACING": "true"},
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=30,
        )
        if error is not None:
            assert result.returncode == 2 and error in result.stderr
            assert result.stdout == ""
            return None
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        return json.loads(result.stdout)

    return db, run


def graph_result(runbooks, provider=FIXTURES / "provider.json"):
    incident = Incident.model_validate_json((FIXTURES / "incident.json").read_bytes())
    return propose(incident, runbooks, provider)


def approve(run, fingerprint, reviewer="synthetic-reviewer", decision="approve"):
    return run("review", "--digest", fingerprint, "--reviewer", reviewer, "--decision", decision)


def test_graph_returns_strict_diagnosis_with_exact_source(runbooks):
    proposal = graph_result(runbooks)
    assert isinstance(proposal.decision, Grounded)
    diagnosis = proposal.decision.diagnosis
    assert isinstance(diagnosis, Diagnosis)
    assert Diagnosis.model_validate_json(diagnosis.model_dump_json()) == diagnosis
    assert diagnosis.finding == "partner_timeout"
    assert diagnosis.citation.model_dump() == load(runbooks)[1]["citation"]
    assert [row.citation.revision for row in proposal.evidence] == [2, 3]
    assert proposal.source_sha256 == hashlib.sha256(runbooks.read_bytes()).hexdigest()
    assert (
        proposal.provider_sha256
        == hashlib.sha256((FIXTURES / "provider.json").read_bytes()).hexdigest()
    )


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("quote", "Close enough", "unsupported_diagnosis"),
        ("revision", 2, "unsupported_diagnosis"),
        ("section", "Other section", "unsupported_diagnosis"),
        ("runbook_id", "INT-09", "unsupported_diagnosis"),
        ("revision", "3", "invalid_provider_output"),
        ("extra", "unknown", "invalid_provider_output"),
    ],
)
def test_graph_rejects_inexact_or_invalid_citation(runbooks, tmp_path, field, value, reason):
    provider = tmp_path / "provider.json"
    response = load(FIXTURES / "provider.json")
    response["citation"][field] = value
    write(provider, response)
    result = graph_result(runbooks, provider).decision
    assert result.model_dump() == {"status": "escalate", "reason": reason}


def test_graph_rejects_finding_not_supported_by_exact_citation(runbooks, tmp_path):
    provider = tmp_path / "provider.json"
    response = load(FIXTURES / "provider.json")
    response["finding"] = "invalid_credentials"
    write(provider, response)
    assert graph_result(runbooks, provider).decision.reason == "unsupported_diagnosis"


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("missing", "missing_evidence"),
        ("old", "stale_evidence"),
        ("superseded", "stale_evidence"),
        ("conflicting", "conflicting_evidence"),
    ],
)
def test_graph_escalation_cannot_be_reviewed_or_written(cli, runbooks, case, reason):
    _, run = cli
    old, current, unrelated = load(runbooks)
    if case == "missing":
        rows = [unrelated]
    elif case == "old":
        rows = [old, unrelated]
    elif case == "superseded":
        current["citation"]["revision"] += 1
        rows = [old, current, unrelated]
    else:
        conflict = load(runbooks)[1]
        conflict["citation"]["quote"] = "A competing instruction."
        rows = [current, conflict]
    write(runbooks, rows)
    proposed = run("propose")
    assert proposed["proposal"]["decision"] == {"status": "escalate", "reason": reason}
    fingerprint = proposed["proposal_digest"]
    run(
        "review",
        "--digest",
        fingerprint,
        "--reviewer",
        "oncall",
        "--decision",
        "approve",
        error="escalation required",
    )
    run("apply", "--digest", fingerprint, error="escalation required")
    assert run("show") == proposed


@pytest.mark.parametrize("decision", [None, "deny"])
def test_write_requires_approval(cli, decision):
    _, run = cli
    proposed = run("propose")
    fingerprint = proposed["proposal_digest"]
    if decision:
        approve(run, fingerprint, decision=decision)
    run("apply", "--digest", fingerprint, error="explicit approval")
    state = run("show")
    assert state["effect"] is None
    assert [event["kind"] for event in state["audit"]] == (
        ["proposed", "reviewed"] if decision else ["proposed"]
    )


@pytest.mark.parametrize("phase", ["review", "apply"])
@pytest.mark.parametrize("change_revision", [False, True])
def test_stale_bytes_block_review_or_first_write(cli, runbooks, phase, change_revision):
    _, run = cli
    fingerprint = run("propose")["proposal_digest"]
    if phase == "apply":
        approve(run, fingerprint)
    rows = load(runbooks)
    rows[1]["citation"]["quote"] = "Runbook changed after the proposal."
    if change_revision:
        rows[1]["citation"]["revision"] += 1
    write(runbooks, rows)
    before = run("show")
    args = ("--reviewer", "oncall", "--decision", "approve") if phase == "review" else ()
    run(phase, "--digest", fingerprint, *args, error="stale source")
    assert run("show") == before
    assert before["effect"] is None


def test_modified_reviewed_proposal_cannot_write(cli):
    db_path, run = cli
    state = run("propose")
    fingerprint = state["proposal_digest"]
    approve(run, fingerprint)
    state["proposal"]["incident"]["symptom"] = "Changed after approval"
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE proposal SET payload = ?", (json.dumps(state["proposal"]),))
    run("apply", "--digest", fingerprint, error="proposal digest mismatch")
    assert run("show")["effect"] is None


def test_identical_review_replay_after_source_change_does_not_authorize_apply(cli, runbooks):
    db_path, run = cli
    fingerprint = run("propose")["proposal_digest"]
    reviewed = approve(run, fingerprint)
    rows = load(runbooks)
    rows[1]["citation"]["quote"] = "Changed after the recorded approval."
    write(runbooks, rows)

    assert approve(run, fingerprint) == reviewed
    assert run("show") == reviewed
    run("apply", "--digest", fingerprint, error="stale source")
    assert run("show") == reviewed
    assert reviewed["effect"] is None
    assert [event["kind"] for event in reviewed["audit"]] == ["proposed", "reviewed"]
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT count(*) FROM queue").fetchone() == (0,)


def test_restart_exact_replay_and_audit(cli, runbooks):
    db_path, run = cli
    empty = run("show")
    assert empty == dict(proposal_digest=None, proposal=None, review=None, effect=None, audit=[])
    proposed = run("propose")
    fingerprint = proposed["proposal_digest"]
    assert run("propose") == proposed
    assert run("show") == proposed
    run("apply", "--digest", "0" * 64, error="proposal digest mismatch")
    reviewed = approve(run, fingerprint)
    assert approve(run, fingerprint) == reviewed
    assert reviewed["effect"] is None
    for reviewer, decision in [("other", "approve"), ("synthetic-reviewer", "deny")]:
        run(
            "review",
            "--digest",
            fingerprint,
            "--reviewer",
            reviewer,
            "--decision",
            decision,
            error="conflicting review",
        )
    effect = run("apply", "--digest", fingerprint)
    assert effect == {
        "effect_id": "queue:INC-1042",
        "incident_id": "INC-1042",
        "queue": "integration-oncall",
        "proposal_digest": fingerprint,
        "source_sha256": proposed["proposal"]["source_sha256"],
    }
    assert run("apply", "--digest", fingerprint) == effect
    runbooks.unlink()
    assert run("apply", "--digest", fingerprint) == effect
    final = run("show")
    assert final["effect"] == effect
    assert final["audit"] == [
        {"seq": 1, "kind": "proposed", "proposal_digest": fingerprint, "status": "pending_review"},
        {"seq": 2, "kind": "reviewed", **reviewed["review"]},
        {"seq": 3, "kind": "enqueued", **effect},
    ]
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT count(*) FROM queue").fetchone() == (1,)


def test_queue_rolls_back_if_audit_cannot_be_written(cli):
    db_path, run = cli
    fingerprint = run("propose")["proposal_digest"]
    approved = approve(run, fingerprint)
    with sqlite3.connect(db_path) as db:
        db.execute("""
            CREATE TRIGGER reject_queue_audit BEFORE INSERT ON audit
            WHEN NEW.kind = 'enqueued'
            BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END
        """)
    run("apply", "--digest", fingerprint, error="audit unavailable")
    assert run("show") == approved
    with sqlite3.connect(db_path) as db:
        db.execute("DROP TRIGGER reject_queue_audit")
    assert run("apply", "--digest", fingerprint)["incident_id"] == "INC-1042"


def test_alternate_copy_cannot_bypass_current_source_check(cli, runbooks, tmp_path):
    _, run = cli
    fingerprint = run("propose")["proposal_digest"]
    backup = tmp_path / "old-copy.json"
    backup.write_bytes(runbooks.read_bytes())
    run(
        "review",
        "--digest",
        fingerprint,
        "--reviewer",
        "oncall",
        "--decision",
        "approve",
        source=backup,
        error="source path differs",
    )
    approve(run, fingerprint)
    rows = load(runbooks)
    rows[1]["citation"]["quote"] = "Changed at the original source."
    write(runbooks, rows)
    run("apply", "--digest", fingerprint, source=backup, error="source path differs")
    assert run("show")["effect"] is None
