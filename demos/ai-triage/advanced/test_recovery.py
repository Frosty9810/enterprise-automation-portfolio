"""Exercise persisted graph transitions and count SQL receipts independently."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from textwrap import dedent

import pytest
from advanced import recovery
from app.__main__ import FIXTURES

HERE = Path(__file__).resolve().parent


@pytest.fixture
def workspace(tmp_path):
    paths = [
        FIXTURES / "incident.json",
        FIXTURES / "runbooks.json",
        FIXTURES / "provider.json",
        HERE / "grants.json",
    ]
    copies = []
    for path in paths:
        copy = tmp_path / path.name
        copy.write_bytes(path.read_bytes())
        copies.append(copy)
    grant = recovery.Grant(**json.loads(copies[-1].read_bytes())["grants"][0])
    return tmp_path / "test.sqlite3", copies, grant


def test_cli_restart_and_replay(tmp_path):
    path = tmp_path / "cli.sqlite3"

    def cli(module, command, *args, error=None):
        params = ["--db", str(path)]
        flags = [command, *params] if module == "advanced" else [*params, command]
        result = subprocess.run(
            [sys.executable, "-m", module, *flags, *args],
            capture_output=True,
            text=True,
            check=False,
        )
        if error:
            assert result.returncode == 2 and error in result.stderr, result
            return
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    first = cli("advanced", "start")
    assert first["next"] == ["diagnose"]
    second = cli("advanced", "resume")
    assert second["next"] == ["handoff"]
    assert second["decision"]["status"] == "pending_review"
    assert second["checkpoint"] != first["checkpoint"]
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM proposal").fetchone() == (0,)
    final = cli("advanced", "resume")
    assert final["next"] == []
    cli("advanced", "resume", error="no pending recovery")
    digest = ["--digest", final["proposal_digest"]]
    cli("app", "apply", *digest, error="explicit approval")
    cli("app", "review", *digest, "--decision", "approve", "--reviewer", "demo")
    effect = cli("app", "apply", *digest)
    assert effect == cli("app", "apply", *digest)
    assert effect["effect_id"] == "queue:INC-1042"
    with closing(sqlite3.connect(path)) as db:
        for table in ("reservation", "invocation", "queue"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (1,)
        assert db.execute("SELECT kind FROM audit ORDER BY seq").fetchall() == [
            ("proposed",),
            ("reviewed",),
            ("enqueued",),
        ]
        for receipt in (first, second, final):
            assert db.execute(
                "SELECT 1 FROM checkpoints WHERE checkpoint_id=?", (receipt["checkpoint"],)
            ).fetchone()


@pytest.mark.parametrize(
    "change",
    [
        {"principal": "unknown"},
        {"tool": "write"},
        {"topic": "partner-webhook-401"},
        {"runbook_id": "INT-09"},
        {"unexpected": "value"},
    ],
)
def test_denied_before_call(workspace, change, monkeypatch):
    path, files, grant = workspace
    monkeypatch.setattr(recovery, "call", lambda *_: pytest.fail("invoked MCP"))
    with pytest.raises((PermissionError, ValueError)):
        request = recovery.Grant.model_validate(grant.model_dump() | change)
        recovery.run(path, "start", *files, request)
    assert not path.exists()


def test_same_topic_ungranted_runbook_denied_before_db_or_call(workspace, monkeypatch):
    path, files, grant = workspace
    corpus_path = files[1]
    rows = json.loads(corpus_path.read_bytes())
    rows.append(
        {
            **rows[1],
            "citation": {**rows[1]["citation"], "runbook_id": "INT-09", "revision": 4},
        }
    )
    corpus_path.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(recovery, "call", lambda *_: pytest.fail("invoked MCP"))

    with pytest.raises(PermissionError, match="topic exceeds granted runbook"):
        recovery.run(path, "start", *files, grant)
    assert not path.exists()


def test_process_exit_after_reservation_spends_budget(workspace, monkeypatch):
    path, files, grant = workspace
    child = dedent(
        """
        import os
        import sys
        from pathlib import Path

        from advanced import recovery

        async def exit_before_dispatch(*_):
            os._exit(73)

        recovery.call = exit_before_dispatch
        db, *files = map(Path, sys.argv[1:-1])
        grant = recovery.Grant.model_validate_json(sys.argv[-1])
        recovery.run(db, "start", *files, grant)
        """
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            child,
            str(path),
            *(str(file) for file in files),
            grant.model_dump_json(),
        ],
        cwd=HERE.parent,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 73, result

    def assert_ledger():
        with closing(sqlite3.connect(path)) as db:
            [(slot, request)] = db.execute("SELECT slot, request FROM reservation").fetchall()
            assert slot == 1
            assert json.loads(request) == grant.model_dump()
            for table in ("invocation", "proposal", "queue"):
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), table

    assert_ledger()
    monkeypatch.setattr(recovery, "call", lambda *_: pytest.fail("invoked MCP"))
    for command, error in (
        ("resume", "budget exhausted"),
        ("start", "already started"),
        ("resume", "budget exhausted"),
    ):
        with pytest.raises(ValueError, match=error):
            recovery.run(path, command, *files, grant)
        assert_ledger()


def test_invalid_result_spends_budget(workspace, monkeypatch):
    path, files, grant = workspace
    original = recovery.call

    async def corrupt(*args):
        result = await original(*args)
        result["rows"][0]["citation"]["quote"] = "invented"
        return result

    monkeypatch.setattr(recovery, "call", corrupt)
    with pytest.raises(ValueError, match="unsupported MCP"):
        recovery.run(path, "start", *files, grant)
    with pytest.raises(ValueError, match="already started"):
        recovery.run(path, "start", *files, grant)
    for _ in range(2):
        with pytest.raises(ValueError, match="budget exhausted"):
            recovery.run(path, "resume", *files, grant)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM invocation").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM proposal").fetchone() == (0,)


def test_changed_inputs(workspace):
    path, files, grant = workspace
    with pytest.raises(ValueError, match="missing checkpoint"):
        recovery.run(path, "resume", *files, grant)
    recovery.run(path, "start", *files, grant)
    for file in files:
        data = file.read_bytes()
        file.write_bytes(data + b" ")
        with pytest.raises(ValueError, match="changed inputs"):
            recovery.run(path, "resume", *files, grant)
        file.write_bytes(data)
    with pytest.raises(ValueError, match="changed inputs"):
        recovery.run(path, "resume", files[0], FIXTURES / "runbooks.json", *files[2:], grant)
    assert recovery.run(path, "resume", *files, grant)["calls"] == 1
    files[1].write_bytes(files[1].read_bytes() + b" ")
    with pytest.raises(ValueError, match="changed inputs"):
        recovery.run(path, "resume", *files, grant)


def test_stale_revision(workspace):
    path, files, grant = workspace
    rows = json.loads(files[1].read_bytes())
    files[1].write_text(json.dumps(rows[:1]), encoding="utf-8")
    recovery.run(path, "start", *files, grant)
    result = recovery.run(path, "resume", *files, grant)
    assert result["decision"] == {"status": "escalate", "reason": "stale_evidence"}
