import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

# isort: split
import analytics as a

HERE = Path(__file__).resolve().parents[1]
JAN = ("2025-01-01", "2025-02-01")


def run(*args, success=True):
    result = subprocess.run(
        [sys.executable, str(HERE / "analytics.py"), *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if success:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    assert result.returncode != 0
    return result.stderr


@pytest.fixture
def warehouse(monkeypatch):
    dsn = os.environ["DATABASE_URL"]
    schema = "analytics_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as db:
        assert db.info.server_version // 10000 == 17
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        scoped = make_conninfo(dsn, options=f"-c search_path={schema}")
        monkeypatch.setenv("DATABASE_URL", scoped)
        try:
            seeded = run("prepare")
            assert seeded["rows"] == 7
            yield scoped
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_catalog_provenance_refuses_altered_bytes(tmp_path):
    catalog = a.load_catalog(a.SOURCE)
    assert len(catalog.entries) == 7
    for name in ("SOURCE.json", "snapshot.geojson"):
        (tmp_path / name).write_bytes((a.SOURCE / name).read_bytes())
    path = tmp_path / "snapshot.geojson"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="manifest does not match"):
        a.load_catalog(tmp_path)


def test_count_route_reports_seven_real_features(warehouse):
    result = run("start", "count", *JAN)
    assert result["status"] == "complete"
    assert result["result"] == {"count": 7}
    assert result["trace"] == ["event_count"]
    assert result["snapshot"] == a.load_catalog(a.SOURCE).digest
    assert result["pending"] == []


def test_daily_subgraph_fills_empty_days(warehouse):
    result = run("start", "daily", "2025-01-01", "2025-01-04")
    assert result["status"] == "complete"
    assert result["trace"] == ["events_by_day", "fill_days"]
    assert result["result"] == {
        "count": 2,
        "days": [
            {"day": "2025-01-01", "count": 1},
            {"day": "2025-01-02", "count": 1},
            {"day": "2025-01-03", "count": 0},
        ],
    }


def test_pause_resumes_from_postgres_in_fresh_process(warehouse):
    waiting = run("start", "daily", *JAN)
    thread = waiting["thread_id"]
    assert waiting["status"] == "waiting_review"
    assert waiting["trace"] == [] and "result" not in waiting
    assert waiting["pending"][0]["source_sha256"] == waiting["snapshot"]
    assert run("status", thread) == waiting

    completed = run("resume", thread, "approve")
    assert completed["status"] == "complete"
    assert completed["trace"] == ["review", "events_by_day", "fill_days"]
    assert completed["result"]["count"] == 7
    assert len(completed["result"]["days"]) == 31
    assert run("status", thread) == completed
    assert "no pending review" in run("resume", thread, "approve", success=False)


def test_denial_and_cross_thread_isolation(warehouse):
    one = run("start", "daily", *JAN)
    two = run("start", "daily", *JAN)
    assert one["thread_id"] != two["thread_id"]
    denied = run("resume", one["thread_id"], "deny")
    assert denied["status"] == "denied"
    assert denied["trace"] == ["review"] and "result" not in denied
    assert run("status", two["thread_id"]) == two


def test_snapshot_change_refuses_resume_without_consuming_review(
    warehouse, monkeypatch, tmp_path, capsys
):
    waiting = run("start", "daily", *JAN)
    raw = (a.SOURCE / "snapshot.geojson").read_bytes() + b" "
    manifest = json.loads((a.SOURCE / "SOURCE.json").read_bytes())
    manifest["sha256"] = hashlib.sha256(raw).hexdigest()
    (tmp_path / "snapshot.geojson").write_bytes(raw)
    (tmp_path / "SOURCE.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(a, "SOURCE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["analytics.py", "resume", waiting["thread_id"], "approve"])
    with pytest.raises(SystemExit) as exc:
        a.main()
    assert exc.value.code == 1
    assert "start a fresh review" in capsys.readouterr().err
    assert run("status", waiting["thread_id"]) == waiting


def test_warehouse_damage_routes_to_operator(warehouse):
    with psycopg.connect(warehouse) as db:
        db.execute(
            "UPDATE analytics_events SET occurred_on = '2025-01-31' WHERE event_id = 'us6000pgv4'"
        )
    result = run("start", "count", *JAN)
    assert result["status"] == "needs_operator"
    assert result["result"] == {"reason": "catalog_mismatch"}


def test_dropped_table_routes_to_operator(warehouse):
    with psycopg.connect(warehouse) as db:
        db.execute("DROP TABLE analytics_events")
    result = run("start", "count", *JAN)
    assert result["status"] == "needs_operator"
    assert result["result"] == {"reason": "warehouse_error"}


@pytest.mark.parametrize(
    ("start", "end"), [("2024-12-31", "2025-01-03"), ("2025-01-05", "2025-01-01")]
)
def test_query_dates_stay_in_catalog(start, end):
    with pytest.raises(ValueError, match="half-open interval"):
        a.dates(start, end)
