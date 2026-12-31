"""Real SQL, frozen USGS source files and explicit fault injection."""

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import event_time  # noqa: E402
import pipeline  # noqa: E402
import projection_upgrade as upgrade  # noqa: E402
from verify_sqlite import verify  # noqa: E402


def populate_v1():
    return [event_time.backfill(month, apply=True)["receipt"] for month in ("february", "january")]


def v1_state():
    with pipeline.connect() as db:
        return [
            db.execute(query).fetchall()
            for query in (
                "SELECT * FROM events ORDER BY id",
                "SELECT * FROM batches ORDER BY batch",
                "SELECT * FROM outcomes ORDER BY batch, record_index",
                "SELECT * FROM quarantine ORDER BY batch, record_index",
            )
        ], event_time.daily_report(date(2025, 1, 1), date(2025, 3, 1))


def cli(command, *, error=None):
    result = subprocess.run(
        [sys.executable, str(pipeline.ROOT / "projection_upgrade.py"), command],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if error:
        assert result.returncode == 1 and error in result.stderr, result
        return
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def expected_report():
    rows = []
    checkpoints = []
    for month, directory in (("2025-01", pipeline.ROOT), ("2025-02", pipeline.ROOT / "february")):
        raw = (directory / "snapshot.geojson").read_bytes()
        batch = hashlib.sha256(raw).hexdigest()
        features = json.loads(raw)["features"]
        checkpoints.append({"month": month, "batch": batch, "row_count": len(features)})
        for i, feature in enumerate(features):
            rows.append(
                dict(
                    month=month,
                    batch=batch,
                    record_index=i,
                    event_id=feature["id"],
                    updated=feature["properties"]["updated"],
                    significance=feature["properties"]["sig"],
                )
            )
    return {
        "contract_version": 2,
        "checkpoints": checkpoints,
        "observations": sorted(rows, key=lambda r: (r["month"], r["event_id"])),
    }


def test_upgrade_preserves_existing_v1_receipts_events_and_report(db):
    receipts = populate_v1()
    before = v1_state()
    for command in ("step", "resume"):
        upgrade.run(command)
        assert v1_state() == before
    assert populate_v1() == receipts


def test_checkpoint_resume_across_processes_matches_clean_rebuild(new_schema):
    new_schema()
    populate_v1()
    assert cli("status")["checkpoints"] == []
    partial = cli("step")
    assert [r["row_count"] for r in partial["checkpoints"]] == [7]
    assert cli("status") == partial
    cli("report", error="incomplete")
    assert [r["row_count"] for r in cli("resume")["checkpoints"]] == [7, 3]
    resumed = cli("report")
    new_schema()
    populate_v1()
    cli("resume")
    assert resumed == cli("report") == expected_report()
    assert verify(resumed)["observations"] == 10
    values = {r["event_id"]: r["significance"] for r in resumed["observations"]}
    assert (values["us6000pi9w"], values["us7000pfmk"]) == (2787, 554)


def test_failed_second_checkpoint_rolls_back_only_second_batch(db):
    populate_v1()
    partial = upgrade.step()
    with pipeline.connect() as conn:
        conn.execute(
            "ALTER TABLE significance_checkpoints ADD CONSTRAINT injected CHECK (month = '2025-01')"
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        upgrade.run("resume")
    assert upgrade.inspect() == partial
    with pipeline.connect() as conn:
        rows = conn.execute(
            "SELECT batch, count(*) AS n FROM significance_observations GROUP BY batch"
        ).fetchall()
        assert rows == [{"batch": partial["checkpoints"][0]["batch"], "n": 7}]
        conn.execute("ALTER TABLE significance_checkpoints DROP CONSTRAINT injected")
    upgrade.run("resume")
    assert upgrade.inspect(report=True) == expected_report()


@pytest.mark.parametrize("fault", ["substituted", "missing", "unknown_contract"])
def test_persisted_plan_rejects_changed_source_or_unknown_contract(
    db, tmp_path, monkeypatch, fault
):
    populate_v1()
    if fault == "unknown_contract":
        with pipeline.connect() as conn:
            conn.execute((pipeline.ROOT / "projection_v2.sql").read_text(encoding="utf-8"))
            conn.execute(
                "INSERT INTO significance_plan VALUES (true, 99, %s, %s)",
                tuple(upgrade.BATCHES.values()),
            )
    else:
        upgrade.step()
        start, end, directory, url = event_time.WINDOWS["february"]
        shutil.copy(directory / "SOURCE.json", tmp_path)
        if fault == "substituted":
            raw = (directory / "snapshot.geojson").read_bytes() + b" "
            (tmp_path / "snapshot.geojson").write_bytes(raw)
            source = json.loads((tmp_path / "SOURCE.json").read_bytes())
            source["sha256"] = hashlib.sha256(raw).hexdigest()
            (tmp_path / "SOURCE.json").write_text(json.dumps(source), encoding="utf-8")
        monkeypatch.setitem(event_time.WINDOWS, "february", (start, end, tmp_path, url))

    def state():
        with pipeline.connect() as conn:
            return [
                conn.execute(query).fetchall()
                for query in (
                    "SELECT * FROM significance_plan",
                    "SELECT * FROM significance_checkpoints ORDER BY month",
                    "SELECT * FROM significance_observations ORDER BY batch, record_index",
                )
            ]

    before = state()
    with pytest.raises(
        (ValueError, FileNotFoundError), match="pinned|unsupported|snapshot.geojson"
    ):
        upgrade.run("resume")
    assert state() == before


def test_completed_resume_and_report_are_idempotent(db):
    receipts = populate_v1()
    done = cli("resume")
    report = cli("report")
    assert len(report["observations"]) == 10 and len(done["checkpoints"]) == 2
    assert cli("resume") == cli("step") == done
    assert cli("report") == report
    assert populate_v1() == receipts


def test_requires_both_v1_receipts(db):
    event_time.backfill("january", apply=True)
    with pytest.raises(ValueError, match="missing or incompatible v1 batch receipt"):
        upgrade.step()
    assert upgrade.inspect()["checkpoints"] == []
    with pipeline.connect() as conn:
        assert not upgrade.plan_exists(conn)


def test_significance_contract_keeps_unknown_distinct_from_zero():
    feature = {"id": "fault", "properties": {}}
    assert upgrade.significance(feature, "batch", 9) is None
    for value in (None, 0):
        feature["properties"]["sig"] = value
        assert upgrade.significance(feature, "batch", 9) == value
    for invalid in ("0", False, 1.5, 2**63):
        feature["properties"]["sig"] = invalid
        with pytest.raises(ValueError, match=r"batch record 9 \(fault\)"):
            upgrade.significance(feature, "batch", 9)
