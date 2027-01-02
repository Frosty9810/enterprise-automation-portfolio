import json

import pytest
import source


def test_default_registry_verification_has_no_network(monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("default registry verification attempted a provider read")

    monkeypatch.setattr(source, "build_opener", denied)
    agencies, checksum = source.load_registry(source.ROOT / "data")
    assert sorted(agencies) == list(source.CODES)
    assert checksum == source.sha((source.ROOT / "data" / source.SNAPSHOT_NAME).read_bytes())


def test_refresh_projects_only_allowed_fields_and_records_upstream_hash(monkeypatch, tmp_path):
    monkeypatch.setattr(source, "STATE_DIR", tmp_path / "refresh-state")
    agencies, _ = source.load_registry(source.ROOT / "data")
    rows = [{"discard": "fixture", **agencies[code]} for code in reversed(source.CODES)]
    rows.append({"toptier_code": "000", "discard": "unselected fixture"})
    raw = source.encode({"results": rows})
    monkeypatch.setattr(source, "fetch", lambda: raw)

    manifest = source.refresh(tmp_path)
    assert manifest["upstream_sha256"] == source.sha(raw)
    assert manifest["upstream_record_count"] == 6
    assert manifest["record_count"] == 5
    assert source.load_registry(tmp_path) == (agencies, manifest["sha256"])
    snapshot = json.loads((tmp_path / source.SNAPSHOT_NAME).read_bytes())
    assert [row["toptier_code"] for row in snapshot] == list(source.CODES)
    assert all(set(row) == set(source.FIELDS) for row in snapshot)


def test_invalid_refresh_preserves_both_files(monkeypatch, tmp_path):
    monkeypatch.setattr(source, "STATE_DIR", tmp_path / "refresh-state")
    directory = source.ROOT / "data"
    before = {
        name: (directory / name).read_bytes()
        for name in (source.SNAPSHOT_NAME, source.MANIFEST_NAME)
    }
    for name, content in before.items():
        (tmp_path / name).write_bytes(content)
    agencies, _ = source.load_registry(directory)
    rows = [*agencies.values(), agencies["012"]]
    monkeypatch.setattr(source, "fetch", lambda: source.encode({"results": rows}))

    with pytest.raises(ValueError, match="selected agency rows"):
        source.refresh(tmp_path)
    assert {name: (tmp_path / name).read_bytes() for name in before} == before
