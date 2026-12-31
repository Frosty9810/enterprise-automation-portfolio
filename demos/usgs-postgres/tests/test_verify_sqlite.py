"""Pin the SQLite comparison to the raw USGS revisions and reject report drift."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_sqlite import reference_report, verify  # noqa: E402


def test_sqlite_reads_frozen_monthly_significance():
    report = reference_report()
    assert [row["row_count"] for row in report["checkpoints"]] == [7, 3]
    rows = report["observations"]
    assert len({row["event_id"] for row in rows}) == 10
    assert [
        sum(row["significance"] for row in rows if row["month"] == month)
        for month in ("2025-01", "2025-02")
    ] == [7066, 2310]
    assert {row["event_id"]: row["significance"] for row in rows}["us6000pi9w"] == 2787


@pytest.mark.parametrize("change", ["order", "omission", "revision", "type", "checkpoint"])
def test_sqlite_rejects_drift(change):
    report = reference_report()
    rows = report["observations"]
    if change == "order":
        rows.reverse()
    elif change == "omission":
        rows.pop()
    elif change == "revision":
        rows[0]["updated"] += 1
    elif change == "type":
        rows[0]["record_index"] = float(rows[0]["record_index"])
    else:
        report["checkpoints"][0]["batch"] = report["checkpoints"][1]["batch"]
    with pytest.raises(ValueError, match="differs from SQLite"):
        verify(report)


def test_cli_rejects_duplicate_fields_even_when_last_value_matches():
    raw = json.dumps(reference_report()).replace('"updated":', '"updated": 0, "updated":', 1)
    verifier = Path(__file__).resolve().parents[1] / "verify_sqlite.py"
    result = subprocess.run(
        [sys.executable, str(verifier)], input=raw, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 1 and "duplicate JSON field" in result.stderr
