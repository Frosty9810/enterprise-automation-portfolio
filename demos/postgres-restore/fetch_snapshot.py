"""Verify the committed USGS projection offline, or reproduce it from a catalog response."""

import argparse
import csv
import hashlib
import io
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen

DATA = Path(__file__).resolve().parent / "data"
COLUMNS = ["event_id", "occurred_ms", "updated_ms", "source_network", "magnitude_milli"]
QUERY = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&catalog=us"
    "&starttime=2025-01-01T00%3A00%3A00&endtime=2025-06-30T23%3A59%3A59.999"
    "&eventtype=earthquake&orderby=time-asc&limit=20000"
)
START_MS = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp()) * 1000
STOP_MS = int(datetime(2025, 7, 1, tzinfo=UTC).timestamp()) * 1000
MAX_BYTES = 32 * 1024 * 1024


def project(raw):
    payload = json.loads(raw, parse_float=Decimal)
    features = payload["features"]
    metadata = payload["metadata"]
    if (
        payload["type"] != "FeatureCollection"
        or metadata["status"] != 200
        or metadata["url"] != QUERY
        or not 0 < len(features) < 20_000
    ):
        raise ValueError("unexpected or potentially truncated USGS response")
    rows = {}
    for event in features:
        key = event["id"]
        fields = event["properties"]
        occurred = fields["time"]
        updated = fields["updated"]
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]+", key)
            or key in rows
            or fields["type"] != "earthquake"
            or fields["net"] != "us"
            or type(occurred) is not int
            or type(updated) is not int
            or not START_MS <= occurred < STOP_MS
        ):
            raise ValueError(f"invalid, duplicate, or out-of-scope event: {key!r}")
        mag = fields["mag"]
        milli = None
        if mag is not None:
            if type(mag) not in (int, Decimal):
                raise ValueError(f"invalid magnitude type for {key}")
            value = Decimal(mag)
            if not value.is_finite():
                raise ValueError(f"non-finite magnitude for {key}")
            numerator, denominator = value.as_integer_ratio()
            milli, remainder = divmod(numerator * 1000, denominator)
            if remainder:
                raise ValueError(f"magnitude cannot be represented in thousandths for {key}")
        rows[key] = (key, occurred, updated, fields["net"], milli)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(rows[key] for key in sorted(rows))
    return output.getvalue().encode("utf-8")


def verify_csv(data, expected):
    digest = hashlib.sha256(data).hexdigest()
    count = data.count(b"\n") - 1
    if (
        digest != expected["csv_sha256"]
        or len(data) != expected["csv_bytes"]
        or count != expected["row_count"]
    ):
        raise ValueError(f"projection differs from frozen snapshot: rows={count}, sha256={digest}")
    return {"rows": count, "csv_bytes": len(data), "csv_sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--raw", type=Path, help="project an existing raw GeoJSON response")
    sources.add_argument("--refetch", action="store_true", help="explicitly request the USGS API")
    parser.add_argument("--write", type=Path, help="write verified projection to a new file")
    args = parser.parse_args()
    expected = json.loads((DATA / "EXPECTED.json").read_bytes())
    manifest = json.loads((DATA / "SOURCE.json").read_bytes())
    raw = None
    if args.refetch:
        with urlopen(QUERY, timeout=90) as response:
            raw = response.read(MAX_BYTES + 1)
    elif args.raw:
        with args.raw.open("rb") as response:
            raw = response.read(MAX_BYTES + 1)
    if raw is None:
        data = (DATA / "events.csv").read_bytes()
        receipt = verify_csv(data, expected)
    else:
        if len(raw) > MAX_BYTES:
            raise ValueError("USGS response exceeds the 32 MiB limit")
        data = project(raw)
        receipt = verify_csv(data, expected)
        raw_hash = hashlib.sha256(raw).hexdigest()
        receipt.update(
            raw_sha256=raw_hash, matches_original_response=raw_hash == manifest["raw_sha256"]
        )
    if args.write:
        with args.write.open("xb") as output:
            output.write(data)
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
