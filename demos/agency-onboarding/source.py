"""Build and verify the small Treasury federal-agency reference snapshot."""

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
URL = "https://api.usaspending.gov/api/v2/references/toptier_agencies/?format=json"
POLICY = "https://www.usaspending.gov/about?section=data-quality"
LICENSE = "USAspending reuse policy (federal agency reference fields only)"
CREDIT = "U.S. Department of the Treasury, Bureau of the Fiscal Service, USAspending.gov"
CODES = ("012", "068", "069", "089", "097")
FIELDS = ("toptier_code", "agency_name", "abbreviation")
PAYLOAD_MAX = 1_000_000
SNAPSHOT_NAME = "agencies.json"
MANIFEST_NAME = "SOURCE.json"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def valid_text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def registry(rows):
    if not isinstance(rows, list) or len(rows) != len(CODES):
        raise ValueError("expected exactly the selected agency rows")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise ValueError("unexpected agency field set")
        code = row["toptier_code"]
        if not isinstance(code, str) or code not in CODES or code in result:
            raise ValueError("unexpected or duplicate agency code")
        if not valid_text(row["agency_name"], 160) or not valid_text(row["abbreviation"], 24):
            raise ValueError("invalid agency label")
        result[code] = row
    return result


def projection(raw):
    source = decode(raw)
    if not isinstance(source, dict) or not isinstance(source.get("results"), list):
        raise ValueError("expected Treasury results array")
    rows = source["results"]
    if not len(CODES) <= len(rows) <= 500 or any(not isinstance(r, dict) for r in rows):
        raise ValueError("unexpected Treasury results bounds")
    selected = [
        {field: row.get(field) for field in FIELDS}
        for row in rows
        if row.get("toptier_code") in CODES
    ]
    selected_by_code = registry(selected)
    return encode([selected_by_code[code] for code in CODES]), len(rows)


def load_registry(directory):
    raw = (directory / SNAPSHOT_NAME).read_bytes()
    manifest = decode((directory / MANIFEST_NAME).read_bytes())
    if not isinstance(manifest, dict):
        raise ValueError("expected source manifest")
    expected = {
        "url": URL,
        "credit": CREDIT,
        "license": LICENSE,
        "policy_url": POLICY,
        "selected_codes": list(CODES),
        "selected_fields": list(FIELDS),
        "record_count": len(CODES),
        "sha256": sha(raw),
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("source manifest mismatch")
    timestamp = manifest.get("retrieved_at")
    if (
        not isinstance(timestamp, str)
        or "T" not in timestamp
        or datetime.fromisoformat(timestamp).utcoffset() != timedelta(0)
    ):
        raise ValueError("invalid UTC retrieval timestamp")
    raw_sha = manifest.get("upstream_sha256")
    if (
        not isinstance(raw_sha, str)
        or len(raw_sha) != 64
        or any(char not in "0123456789abcdef" for char in raw_sha)
    ):
        raise ValueError("invalid recorded upstream digest")
    count = manifest.get("upstream_record_count")
    if type(count) is not int or not len(CODES) <= count <= 500:
        raise ValueError("invalid recorded upstream count")
    return registry(decode(raw)), expected["sha256"]


def fetch():
    request = Request(URL, headers={"Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200:
            raise ValueError(f"unexpected Treasury HTTP status: {response.status}")
        raw = response.read(PAYLOAD_MAX + 1)
    if len(raw) > PAYLOAD_MAX:
        raise ValueError("Treasury response exceeded the size limit")
    return raw


def refresh(directory):
    raw = fetch()
    selected, source_count = projection(raw)
    manifest = {
        "url": URL,
        "credit": CREDIT,
        "license": LICENSE,
        "policy_url": POLICY,
        "selected_codes": list(CODES),
        "selected_fields": list(FIELDS),
        "retrieved_at": datetime.now(UTC).isoformat(),
        "upstream_record_count": source_count,
        "upstream_sha256": sha(raw),
        "record_count": len(CODES),
        "sha256": sha(selected),
    }
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as scratch:
        staged = Path(scratch)
        (staged / SNAPSHOT_NAME).write_bytes(selected)
        (staged / MANIFEST_NAME).write_bytes(encode(manifest))
        load_registry(staged)
        for name in (SNAPSHOT_NAME, MANIFEST_NAME):
            (staged / name).replace(directory / name)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "data")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    try:
        if args.refresh:
            result = refresh(args.directory)
        else:
            rows, checksum = load_registry(args.directory)
            result = {"record_count": len(rows), "sha256": checksum}
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"source verification failed: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    sys.exit(main())
