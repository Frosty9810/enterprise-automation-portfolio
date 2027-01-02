"""Refresh policy tests. All transports and clock changes are synthetic fault injection."""

import io
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pipeline as p  # noqa: E402

NOW = datetime(2030, 1, 1, tzinfo=UTC)
RAW = (p.ROOT / "snapshot.geojson").read_bytes()


def test_failed_attempt_consumes_budget_until_inclusive_interval(tmp_path):
    calls = []

    def unavailable():
        calls.append(1)
        raise TimeoutError("synthetic upstream timeout")

    with pytest.raises(TimeoutError):
        p.refresh(tmp_path, unavailable, clock=lambda: NOW)
    with pytest.raises(ValueError, match="minimum interval"):
        p.refresh(tmp_path, unavailable, clock=lambda: NOW + timedelta(seconds=59.999))
    later = NOW + timedelta(seconds=60)
    result = p.refresh(tmp_path, lambda: (RAW, later.isoformat()), clock=lambda: later)
    assert len(calls) == 1
    assert result["retrieval_budget"] == {
        "max_requests": 1,
        "min_interval_seconds": 60,
        "max_bytes": 1_000_000,
    }


def test_simultaneous_refreshes_make_one_request(tmp_path):
    def attempt(_):
        try:
            p.refresh(tmp_path, lambda: (RAW, NOW.isoformat()), clock=lambda: NOW)
            return "refreshed"
        except ValueError as exc:
            assert "minimum interval" in str(exc)
            return "limited"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == ["limited", "refreshed"]


@pytest.mark.parametrize(
    "age_seconds, accepted", [(90 * 86400 - 1, True), (90 * 86400, False), (-1, False)]
)
def test_freshness_boundary_preserves_previous_pair(tmp_path, age_seconds, accepted):
    for name in ("SOURCE.json", "snapshot.geojson"):
        (tmp_path / name).write_bytes((p.ROOT / name).read_bytes())
    before = (tmp_path / "SOURCE.json").read_bytes()
    stamp = NOW - timedelta(seconds=age_seconds)
    if accepted:
        source = p.refresh(tmp_path, lambda: (RAW, stamp.isoformat()), clock=lambda: NOW)
        assert (
            p.require_fresh(source, NOW)["expires_at"] == (stamp + timedelta(days=90)).isoformat()
        )
    else:
        with pytest.raises(ValueError, match="future-dated or stale"):
            p.refresh(tmp_path, lambda: (RAW, stamp.isoformat()), clock=lambda: NOW)
        assert (tmp_path / "SOURCE.json").read_bytes() == before
        assert (tmp_path / "snapshot.geojson").read_bytes() == RAW


@pytest.mark.parametrize(
    "declared, size, accepted, expected_read",
    [
        (1_000_001, 0, False, 0),
        (1_000_000, 1_000_000, True, 1_000_000),
        (None, 1_000_001, False, 1_000_000),
        (8, 7, False, 7),
    ],
)
def test_download_byte_ceiling(monkeypatch, declared, size, accepted, expected_read):
    class Response(io.BytesIO):
        status = 200
        headers = {} if declared is None else {"Content-Length": str(declared)}

        def close(self):
            self.consumed = self.tell()
            super().close()

    response = Response(b"x" * size)
    calls = []

    class Opener:
        def open(self, url, *, timeout):
            calls.append(url)
            return response

    monkeypatch.setattr(p, "build_opener", lambda *_: Opener())
    if accepted:
        assert len(p.fetch()[0]) == size
    else:
        with pytest.raises(ValueError):
            p.fetch()
    assert calls == [p.URL]
    assert response.consumed == expected_read


def test_modified_manifest_budget_refused_before_request(tmp_path):
    (tmp_path / "snapshot.geojson").write_bytes(RAW)
    manifest = json.loads((p.ROOT / "SOURCE.json").read_bytes())
    manifest["retrieval_budget"]["max_requests"] = True
    (tmp_path / "SOURCE.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="provenance mismatch"):
        p.refresh(
            tmp_path, lambda: pytest.fail("budget mismatch issued a request"), clock=lambda: NOW
        )


def test_february_and_historical_january_remain_replayable(tmp_path, monkeypatch):
    import event_time

    month = event_time.WINDOWS["february"]
    raw = (month[2] / "snapshot.geojson").read_bytes()
    monkeypatch.setitem(event_time.WINDOWS, "february", (*month[:2], tmp_path, month[3]))
    monkeypatch.setattr(p, "fetch", lambda url: (raw, datetime.now(UTC).isoformat()))
    result = event_time.refresh_window("february")
    assert result["url"] == month[3]
    assert result["feature_count"] == 3
    with pytest.raises(ValueError, match="minimum interval"):
        event_time.refresh_window("february")

    manifest = json.loads((p.ROOT / "SOURCE.json").read_bytes())
    del manifest["stale_after_days"], manifest["retrieval_budget"]
    manifest["retrieved_at"] = "2020-01-01T00:00:00+00:00"
    (tmp_path / "SOURCE.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "snapshot.geojson").write_bytes(RAW)
    records, verified = p.load_snapshot(tmp_path)
    assert len(records) == 7 and verified == manifest


def test_budget_follows_query_across_destinations(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    p.refresh(first, lambda: (RAW, NOW.isoformat()), clock=lambda: NOW)
    with pytest.raises(ValueError, match="minimum interval"):
        p.refresh(
            second, lambda: pytest.fail("second destination issued a request"), clock=lambda: NOW
        )
    assert not (second / "SOURCE.json").exists()


def test_slow_refresh_holds_destination_lock_after_interval(tmp_path):
    import sqlite3

    entered, release = Event(), Event()

    def delayed():
        entered.set()
        assert release.wait(10)
        return RAW, NOW.isoformat()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(p.refresh, tmp_path, delayed, clock=lambda: NOW)
        try:
            assert entered.wait(10)
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                p.refresh(
                    tmp_path,
                    lambda: pytest.fail("overlapping write"),
                    clock=lambda: NOW + timedelta(seconds=60),
                )
        finally:
            release.set()
        assert pending.result()["sha256"] == p.sha(RAW)


@pytest.mark.parametrize("window", ["january", "february"])
def test_legacy_window_only_allows_historical_replay(tmp_path, monkeypatch, window):
    import event_time

    start, end, source_dir, url = event_time.WINDOWS[window]
    (tmp_path / "snapshot.geojson").write_bytes((source_dir / "snapshot.geojson").read_bytes())
    manifest = json.loads((source_dir / "SOURCE.json").read_bytes())
    del manifest["retrieval_budget"], manifest["stale_after_days"]
    (tmp_path / "SOURCE.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setitem(event_time.WINDOWS, window, (start, end, tmp_path, url))
    monkeypatch.setattr(p, "fetch", lambda *_: pytest.fail("legacy manifest triggered a request"))
    assert event_time.backfill(window)["source"] == manifest
    with pytest.raises(ValueError, match="expected the current refresh policy"):
        event_time.refresh_window(window)
    monkeypatch.setattr(sys, "argv", ["event_time.py", "check-freshness", window])
    with pytest.raises(SystemExit) as rejected:
        event_time.main()
    assert rejected.value.code == 1


def test_wrong_window_rejected_before_transport(tmp_path):
    for name in ("snapshot.geojson", "SOURCE.json"):
        (tmp_path / name).write_bytes((p.ROOT / "february" / name).read_bytes())
    with pytest.raises(ValueError, match="another USGS query"):
        p.refresh(tmp_path, lambda: pytest.fail("wrong window reached transport"))
