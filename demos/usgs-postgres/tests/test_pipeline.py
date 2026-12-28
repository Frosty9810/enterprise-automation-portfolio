"""Real SQL integration tests. Modified records below are fault injection only."""

import json
import os
import subprocess
import sys
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import event_time as et  # noqa: E402
import pipeline as p  # noqa: E402


@pytest.fixture
def db(monkeypatch):
    import uuid

    name = "test_" + uuid.uuid4().hex
    schema = sql.Identifier(name)
    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn, connect_timeout=5, autocommit=True) as admin:
        assert admin.info.server_version // 10000 == 17
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        monkeypatch.setenv("DATABASE_URL", make_conninfo(dsn, options=f"-c search_path={name}"))
        try:
            yield
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


@pytest.fixture
def samples():
    return json.loads((p.ROOT / "snapshot.geojson").read_bytes())["features"]


def fault(directory, records=None, raw=None):
    if raw is None:
        raw = json.dumps({"type": "FeatureCollection", "features": records}).encode()
    count = len(records) if records is not None else 0
    # The timestamp identifies the actual base snapshot, not a USGS revision.
    source = p.source_for(raw, count, p.load_snapshot(p.ROOT)[1]["retrieved_at"])
    directory.mkdir(exist_ok=True)
    (directory / "snapshot.geojson").write_bytes(raw)
    (directory / "SOURCE.json").write_text(json.dumps(source), encoding="utf-8")
    return directory


def state():
    with p.connect() as conn:
        return tuple(
            conn.execute(query).fetchall()
            for query in (
                "SELECT * FROM events ORDER BY id",
                "SELECT * FROM batches ORDER BY batch",
                "SELECT * FROM outcomes ORDER BY batch, record_index",
                "SELECT * FROM quarantine ORDER BY batch, record_index",
            )
        )


def counts(report):
    return tuple(report[k] for k in p.OUTCOMES)


def test_provenance_hash_count_projection_schema():
    records, source = p.load_snapshot(p.ROOT)
    assert source["sha256"] == p.sha((p.ROOT / "snapshot.geojson").read_bytes())
    assert source["feature_count"] == len(records) == 7
    assert {row["id"] for row in records} == {
        "us6000pgv4",
        "us6000phap",
        "us6000pi09",
        "us6000pi9w",
        "us6000pjig",
        "us6000pjny",
        "us6000pl8h",
    }
    assert all(set(p.projection(r)) == set(p.FIELDS) for r in records)


def test_real_seed_reconciles_sql(db):
    report = p.seed(p.ROOT)
    records, source = p.load_snapshot(p.ROOT)
    events, batches, outcomes, quarantine = state()
    assert report["source"] == source
    assert counts(report) == (7, 0, 0, 0, 0)
    assert len(events) == len(outcomes) == 7 and len(batches) == 1 and not quarantine
    assert {e["id"]: (e["updated"], e["mag"]) for e in events} == {
        r["id"]: (r["properties"]["updated"], r["properties"]["mag"]) for r in records
    }


def test_exact_replay_immutable(db):
    first = p.seed(p.ROOT)
    saved = state()
    assert p.seed(p.ROOT) == first
    assert state() == saved


def test_tampered_snapshot_changes_no_tables(db, tmp_path):
    p.seed(p.ROOT)
    saved = state()
    for name in ("SOURCE.json", "snapshot.geojson"):
        (tmp_path / name).write_bytes((p.ROOT / name).read_bytes())
    with (tmp_path / "snapshot.geojson").open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="provenance mismatch"):
        p.seed(tmp_path)
    assert state() == saved


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b'{"type":"Feature"}', "FeatureCollection"),
        (b'{"type":"FeatureCollection","features":[],"features":[]}', "duplicate JSON key"),
    ],
)
def test_invalid_envelope_changes_no_tables(db, tmp_path, raw, message):
    p.seed(p.ROOT)
    saved = state()
    with pytest.raises(ValueError, match=message):
        p.seed(fault(tmp_path, raw=raw))
    assert state() == saved


def test_duplicate_ids_fail_before_writes(db, samples, tmp_path):
    p.seed(p.ROOT)
    saved = state()
    with pytest.raises(ValueError, match="duplicate feature ID"):
        p.seed(fault(tmp_path, samples[:1] * 2))
    assert state() == saved


def test_duplicate_projection_and_subset_absence(db, samples, tmp_path):
    first = p.seed(p.ROOT)
    samples[0]["properties"]["unknown"] = "fault injection"
    later = p.seed(fault(tmp_path, samples[:1]))
    assert counts(later) == (0, 0, 1, 0, 0)
    assert later["batch"] != first["batch"]
    assert len(state()[0]) == 7
    assert p.seed(p.ROOT) == first


def test_canonical_key_order_equivalent_decimals_and_negative_zero(samples):
    candidate = samples[0]
    candidate["geometry"]["coordinates"] = [0, 5, Decimal("0.0000000000000000000000000000123")]
    candidate["properties"]["mag"] = 5
    expected = p.projection(candidate)
    equivalent = dict(reversed(list(deepcopy(candidate).items())))
    equivalent["geometry"]["coordinates"] = [
        Decimal("-0.000"),
        Decimal("5.0"),
        Decimal("1.230e-29"),
    ]
    equivalent["properties"]["mag"] = Decimal("5.000")
    assert expected["depth"] == "0.0000000000000000000000000000123"
    assert p.projection_sha(expected) == p.projection_sha(p.projection(equivalent))


def test_nullable_fields_are_null_not_zero(db, samples, tmp_path):
    samples[0]["properties"].update(mag=None, place=None)
    assert counts(p.seed(fault(tmp_path, samples[:1]))) == (1, 0, 0, 0, 0)
    event = state()[0][0]
    assert event["mag"] is event["place"] is None
    samples[0]["properties"]["mag"] = 0
    assert counts(p.seed(fault(tmp_path, samples[:1]))) == (0, 0, 0, 0, 1)


def test_newer_revision_updates_even_with_earlier_occurrence(db, samples, tmp_path):
    p.seed(p.ROOT)
    props = samples[0]["properties"]
    props["updated"] += 1
    props["time"] -= 1000
    assert counts(p.seed(fault(tmp_path, samples[:1]))) == (0, 1, 0, 0, 0)
    row = next(e for e in state()[0] if e["id"] == samples[0]["id"])
    assert (row["time"], row["updated"]) == (props["time"], props["updated"])


def test_older_revision_stale_even_with_later_occurrence(db, samples, tmp_path):
    p.seed(p.ROOT)
    previous = state()[0]
    samples[0]["properties"]["updated"] -= 1
    samples[0]["properties"]["time"] += 1000
    assert counts(p.seed(fault(tmp_path, samples[:1]))) == (0, 0, 0, 1, 0)
    assert state()[0] == previous


def test_same_revision_conflict_old_receipt_and_quarantine_immutable(db, samples, tmp_path):
    p.seed(p.ROOT)
    samples[0]["properties"]["place"] = "fault injection"
    first_path = fault(tmp_path / "first", samples[:1])
    first = p.seed(first_path)
    old_quarantine = state()[3]
    assert first["records"][0]["reason"] == "same revision has a different projection"
    assert json.loads(old_quarantine[0]["original"]) == samples[0]
    samples[0]["properties"]["updated"] += 1
    assert counts(p.seed(fault(tmp_path / "newer", samples[:1]))) == (0, 1, 0, 0, 0)
    assert p.seed(first_path) == first
    assert state()[3] == old_quarantine
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"), p.connect() as conn:
        conn.execute("DELETE FROM outcomes")


def test_malformed_row_then_corrected_new_batch_inserts(db, samples, tmp_path):
    corrupted = deepcopy(samples[0])
    corrupted["geometry"] = None
    first = p.seed(fault(tmp_path / "bad", [corrupted, samples[1]]))
    assert counts(first) == (1, 0, 0, 0, 1)
    assert first["records"][0]["record_index"] == 0
    assert counts(p.seed(fault(tmp_path / "corrected", samples[:1]))) == (1, 0, 0, 0, 0)
    assert p.seed(tmp_path / "bad") == first


def test_mixed_outcomes_conserve_and_match_sql(db, samples, tmp_path):
    p.seed(fault(tmp_path / "base", samples[:4]))
    samples[0]["properties"]["updated"] += 1
    samples[2]["properties"]["updated"] -= 1
    samples[3]["geometry"]["coordinates"][0] = 181
    report = p.seed(fault(tmp_path / "mixed", samples[:5]))
    assert sum(counts(report)) == report["input_count"] == 5
    assert counts(report) == (1, 1, 1, 1, 1)
    assert [x["outcome"] for x in report["records"]] == [
        "updated",
        "duplicate",
        "stale",
        "quarantined",
        "inserted",
    ]
    assert len(state()[0]) == 5 and len(state()[3]) == 1


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("updated", True, "expected integer epoch milliseconds: updated"),
        ("updated", 1.0, "expected integer epoch milliseconds: updated"),
        ("time", False, "expected integer epoch milliseconds: time"),
        ("mag", True, "invalid number: mag"),
        ("mag", float("inf"), "non-finite number: mag"),
        ("mag", float("nan"), "non-finite number: mag"),
    ],
)
def test_invalid_timestamp_and_nonfinite_measurements_quarantine(
    db, samples, tmp_path, field, value, message
):
    samples[0]["properties"][field] = value
    report = p.seed(fault(tmp_path, samples[:1]))
    assert counts(report) == (0, 0, 0, 0, 1)
    assert report["records"][0]["reason"].startswith(message)
    assert not state()[0]


def test_transaction_rollback_then_retry(db, samples, tmp_path):
    p.seed(fault(tmp_path / "base", samples[:1]))
    saved = state()
    candidate = fault(tmp_path / "retry", samples)
    with p.connect() as conn:
        conn.execute("ALTER TABLE outcomes ADD CONSTRAINT fault_injection CHECK (record_index < 1)")
    with pytest.raises(psycopg.errors.CheckViolation):
        p.seed(candidate)
    assert state() == saved
    with p.connect() as conn:
        conn.execute("ALTER TABLE outcomes DROP CONSTRAINT fault_injection")
    assert counts(p.seed(candidate)) == (6, 0, 1, 0, 0)


def test_fresh_process_inspection_and_replay(db):
    cmd = [sys.executable, str(p.ROOT / "pipeline.py")]
    report = json.loads(subprocess.check_output(cmd, timeout=20))
    saved = state()
    assert (
        json.loads(subprocess.check_output([*cmd, "--inspect", report["batch"]], timeout=20))
        == report
    )
    assert json.loads(subprocess.check_output(cmd, timeout=20)) == report
    assert state() == saved


@pytest.mark.parametrize("failure", ["transport", "parse", "size", "truncation"])
def test_mock_refresh_failure_preserves_files(tmp_path, failure):
    paths = [tmp_path / f for f in ("SOURCE.json", "snapshot.geojson")]
    for path in paths:
        path.write_bytes((p.ROOT / path.name).read_bytes())
    before = [path.read_bytes() for path in paths]

    def mock_transport():
        if failure == "transport":
            raise TimeoutError("fault injection")
        raw = {
            "parse": b"{",
            "size": b" " * (p.LIMIT + 1),
            "truncation": b'{"type":"FeatureCollection","features":[' + b"null," * 99 + b"null]}",
        }[failure]
        return raw, p.load_snapshot(p.ROOT)[1]["retrieved_at"]

    with pytest.raises((ValueError, TimeoutError)):
        p.refresh(tmp_path, mock_transport)
    assert [path.read_bytes() for path in paths] == before


def test_default_seed_forbids_network(db, monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("HTTPS provider called in default seed")

    monkeypatch.setattr(p, "build_opener", denied)
    assert p.seed(p.ROOT)["input_count"] == 7


def test_mock_refresh_success_preserves_exact_source_bytes(tmp_path):
    raw = (p.ROOT / "snapshot.geojson").read_bytes()
    expected = p.load_snapshot(p.ROOT)[1]
    source = p.refresh(tmp_path, lambda: (raw, expected["retrieved_at"]))
    assert (tmp_path / "snapshot.geojson").read_bytes() == raw
    assert p.load_snapshot(tmp_path)[1] == source == expected


def test_february_preview_validates_real_snapshot_without_database_or_provider(monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("preview touched PostgreSQL or the provider")

    monkeypatch.setattr(p, "connect", denied)
    monkeypatch.setattr(p, "build_opener", denied)
    start, end, directory, url = et.WINDOWS["february"]
    records, source = p.load_snapshot(directory, url=url)
    assert {r["id"] for r in records} == {"us7000pcdl", "us7000pfmk", "us6000pvgx"}
    assert et.backfill("february") == {
        "mode": "preview",
        "start_inclusive": start.isoformat(),
        "end_exclusive": end.isoformat(),
        "source": source,
    }
    assert source["feature_count"] == 3


def test_cli_applies_late_january_after_february_and_replays(db):
    def run(*args):
        cli = [sys.executable, str(p.ROOT / "event_time.py")]
        return json.loads(subprocess.check_output([*cli, *args], timeout=20))

    feb = run("backfill", "february", "--apply")
    assert counts(feb["receipt"]) == (3, 0, 0, 0, 0)
    report_args = ("report", "2025-01-01", "2025-03-01")
    assert run(*report_args)["events"] == 3
    jan = run("backfill", "january", "--apply")
    assert counts(jan["receipt"]) == (7, 0, 0, 0, 0)
    persisted = state()
    assert run("backfill", "january", "--apply") == jan
    assert run("backfill", "february", "--apply") == feb
    assert state() == persisted

    report = run(*report_args)
    assert report["events"] == 10
    assert len(report["days"]) == 59
    feb_days = [r for r in report["days"] if r["events"] and r["day"].startswith("2025-02")]
    assert [(r["day"], r["events"], r["max_magnitude"]) for r in feb_days] == [
        ("2025-02-08", 1, "7.6"),
        ("2025-02-23", 1, "6"),
        ("2025-02-25", 1, "6.1"),
    ]


def test_backfill_rejects_wrong_manifest_and_utc_end_before_writes(monkeypatch, db, tmp_path):
    et.backfill("february", apply=True)
    saved = state()
    start, end, directory, url = et.WINDOWS["february"]
    records = json.loads((directory / "snapshot.geojson").read_bytes())["features"]
    records[0]["properties"]["time"] = et.day_number(end) * et.DAY_MS
    bad = fault(tmp_path, records)
    monkeypatch.setitem(et.WINDOWS, "february", (start, end, bad, url))
    with pytest.raises(ValueError, match="provenance mismatch"):
        et.backfill("february", apply=True)

    manifest = bad / "SOURCE.json"
    approved = json.loads(manifest.read_bytes())
    approved["url"] = url
    manifest.write_text(json.dumps(approved), encoding="utf-8")
    with pytest.raises(ValueError, match="outside the UTC occurrence window"):
        et.backfill("february", apply=True)
    assert state() == saved


def test_report_moves_a_corrected_event_and_preserves_original_receipts(db, samples, tmp_path):
    january = et.backfill("january", apply=True)
    february = et.backfill("february", apply=True)
    begin, boundary, end = date(2025, 1, 1), date(2025, 2, 1), date(2025, 3, 1)
    midnight = et.day_number(boundary) * et.DAY_MS
    modified = samples[0]
    modified["properties"]["updated"] += 1
    modified["properties"]["time"] = midnight
    modified["properties"]["mag"] = None
    corrected = p.seed(fault(tmp_path, [modified]))
    assert counts(corrected) == (0, 1, 0, 0, 0)

    assert et.daily_report(begin, boundary)["events"] == 6
    current = et.daily_report(boundary, end)
    assert current["events"] == 4
    assert current["days"][0] == {
        "day": "2025-02-01",
        "events": 1,
        "measured": 0,
        "max_magnitude": None,
    }
    assert et.backfill("january", apply=True) == january
    assert et.backfill("february", apply=True) == february
    assert et.daily_report(boundary, end) == current


def test_report_groups_negative_epoch_by_utc_floor(db, samples, tmp_path):
    samples[0]["properties"]["time"] = -1
    p.seed(fault(tmp_path, samples[:1]))
    report = et.daily_report(date(1969, 12, 31), date(1970, 1, 2))
    assert [day["events"] for day in report["days"]] == [1, 0]


def test_refresh_checks_source_window_before_replacing_pair(monkeypatch, tmp_path):
    start, end, directory, url = et.WINDOWS["february"]
    for name in ("snapshot.geojson", "SOURCE.json"):
        (tmp_path / name).write_bytes((directory / name).read_bytes())
    monkeypatch.setitem(et.WINDOWS, "february", (start, end, tmp_path, url))
    _, source = p.load_snapshot(tmp_path, url=url)
    # Use the committed January bytes as a valid response outside the requested window.
    raw = (p.ROOT / "snapshot.geojson").read_bytes()

    def fetch_wrong_window(supplied):
        assert supplied == url
        return raw, source["retrieved_at"]

    monkeypatch.setattr(p, "fetch", fetch_wrong_window)
    with pytest.raises(ValueError, match="outside the UTC occurrence window"):
        et.refresh_window("february")
    assert p.load_snapshot(tmp_path, url=url)[1] == source


def test_report_limits_window_before_opening_database(monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("invalid report opened PostgreSQL")

    monkeypatch.setattr(p, "connect", denied)
    with pytest.raises(ValueError, match="between 1 and 62"):
        et.daily_report(date(2025, 1, 1), date(2025, 4, 1))

