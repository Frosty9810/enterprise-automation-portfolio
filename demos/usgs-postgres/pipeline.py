"""Load a bounded USGS extract into PostgreSQL and inspect its durable receipt."""

import argparse
import hashlib
import json
import os
import queue
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent
URL = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
    "&starttime=2025-01-01&endtime=2025-02-01&minmagnitude=6&orderby=time-asc&limit=100"
)
LICENSE = "U.S. public domain (USGS-produced data)"
POLICY = "https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits"
CREDIT = "Credit: U.S. Geological Survey"
LIMIT = 1_000_000
TIMEOUT = 30
MIN_INTERVAL_SECONDS = 60
STALE_AFTER_DAYS = 90
RETRIEVAL_BUDGET = dict(max_requests=1, min_interval_seconds=MIN_INTERVAL_SECONDS, max_bytes=LIMIT)
OUTCOMES = ("inserted", "updated", "duplicate", "stale", "quarantined")
FIELDS = (
    "id",
    "updated",
    "time",
    "mag",
    "place",
    "status",
    "type",
    "net",
    "longitude",
    "latitude",
    "depth",
)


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
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_float=Decimal,
        parse_constant=Decimal,
    )


def feature_id(record):
    value = record.get("id") if isinstance(record, dict) else None
    if isinstance(value, str) and value and "\x00" not in value:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return None
        return value
    return None


def envelope(raw):
    if len(raw) > LIMIT:
        raise ValueError("extract exceeds 1 MB")
    doc = decode(raw)
    if (
        not isinstance(doc, dict)
        or doc.get("type") != "FeatureCollection"
        or not isinstance(doc.get("features"), list)
    ):
        raise ValueError("expected a GeoJSON FeatureCollection with a features array")
    records = doc["features"]
    if len(records) >= 100:
        raise ValueError("query limit reached; possible truncation")
    ids = [key for row in records if (key := feature_id(row)) is not None]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate feature ID in batch")
    return records


def source_for(raw, count, retrieved_at, *, url=URL):
    return dict(
        url=url,
        retrieved_at=retrieved_at,
        feature_count=count,
        sha256=sha(raw),
        license=LICENSE,
        policy_url=POLICY,
        attribution=CREDIT,
        retrieval_budget=RETRIEVAL_BUDGET.copy(),
        stale_after_days=STALE_AFTER_DAYS,
    )


def load_snapshot(directory, *, url=URL):
    with (directory / "snapshot.geojson").open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    provenance = decode((directory / "SOURCE.json").read_bytes())
    records = envelope(raw)
    timestamp = provenance.get("retrieved_at") if isinstance(provenance, dict) else None
    if not isinstance(timestamp, str):
        raise ValueError("invalid SOURCE.json retrieval timestamp")
    parsed = datetime.fromisoformat(timestamp)
    if "T" not in timestamp or parsed.utcoffset() != timedelta(0):
        raise ValueError("SOURCE.json retrieval timestamp must be UTC")
    expected = source_for(raw, len(records), timestamp, url=url)
    # Historical frozen pairs predate the refresh policy. Keep their offline replay valid.
    if "retrieval_budget" not in provenance and "stale_after_days" not in provenance:
        expected.pop("retrieval_budget")
        expected.pop("stale_after_days")
    if json.dumps(provenance, sort_keys=True, default=str) != json.dumps(expected, sort_keys=True):
        raise ValueError("SOURCE.json provenance mismatch")
    return records, provenance


def measurement(value, field):
    if type(value) not in (int, Decimal):
        raise ValueError(f"invalid number: {field}")
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError(f"non-finite number: {field}")
    if not number:
        return "0"
    # PostgreSQL NUMERIC's documented precision bounds. Trim fractional zeroes
    # before checking the scale without rounding through Decimal.normalize().
    _, digits, exponent = number.as_tuple()
    scale = -exponent
    for digit in reversed(digits):
        if digit or scale <= 0:
            break
        scale -= 1
    if number.adjusted() >= 131072 or scale > 16383:
        raise ValueError(f"outside SQL NUMERIC range: {field}")
    rendered = format(number, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def projection(record):
    if not isinstance(record, dict) or record.get("type") != "Feature":
        raise ValueError("expected a GeoJSON Feature")
    key = feature_id(record)
    if key is None:
        raise ValueError("invalid feature ID")
    props, geometry = record.get("properties"), record.get("geometry")
    if not isinstance(props, dict):
        raise ValueError("invalid properties")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise ValueError("expected Point geometry")
    coords = geometry.get("coordinates")
    if not isinstance(coords, list) or len(coords) != 3:
        raise ValueError("expected longitude, latitude and depth")
    result = {"id": key}
    for field in ("updated", "time"):
        value = props.get(field)
        if type(value) is not int or not -(2**63) <= value < 2**63:
            raise ValueError(f"expected integer epoch milliseconds: {field}")
        result[field] = value
    for field in ("place", "status", "type", "net"):
        value = props.get(field)
        if field == "place" and field in props and value is None:
            result[field] = None
            continue
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError(f"invalid text: {field}")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError(f"invalid text: {field}") from exc
        result[field] = value
    for field, value in zip(("longitude", "latitude", "depth"), coords, strict=True):
        result[field] = measurement(value, field)
    if not -180 <= Decimal(result["longitude"]) <= 180:
        raise ValueError("longitude out of bounds")
    if not -90 <= Decimal(result["latitude"]) <= 90:
        raise ValueError("latitude out of bounds")
    result["mag"] = (
        None if "mag" in props and props["mag"] is None else measurement(props.get("mag"), "mag")
    )
    return result


def projection_sha(projected):
    return sha(
        json.dumps(projected, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    )


def original_record(value):
    """Keep original JSON values, including out-of-contract numeric tokens, as text."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return (
            "{" + ",".join(json.dumps(k) + ":" + original_record(v) for k, v in value.items()) + "}"
        )
    if isinstance(value, list):
        return "[" + ",".join(map(original_record, value)) + "]"
    return json.dumps(value)


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5, row_factory=dict_row)


def receipt(db, batch):
    header = db.execute(
        "SELECT source, input_count, inserted, updated, duplicate, stale, quarantined "
        "FROM batches WHERE batch = %s",
        (batch,),
    ).fetchone()
    if header is None:
        return None
    rows = db.execute(
        "SELECT record_index, feature_id, outcome, reason, original FROM outcomes "
        "WHERE batch = %s ORDER BY record_index",
        (batch,),
    ).fetchall()
    counts = {category: sum(row["outcome"] == category for row in rows) for category in OUTCOMES}
    if [row["record_index"] for row in rows] != list(range(header["input_count"])) or any(
        header[k] != v for k, v in counts.items()
    ):
        raise ValueError("stored receipt does not reconcile")
    return {"batch": batch, **header, "records": rows}


def apply_record(db, record):
    try:
        projected = projection(record)
    except ValueError as exc:
        return "quarantined", str(exc)
    digest = projection_sha(projected)
    current = db.execute(
        "SELECT updated, digest FROM events WHERE id = %s", (projected["id"],)
    ).fetchone()
    if current is not None:
        if projected["updated"] < current["updated"]:
            return "stale", None
        if projected["updated"] == current["updated"]:
            if digest == current["digest"]:
                return "duplicate", None
            return "quarantined", "same revision has a different projection"
    values = [projected[field] for field in FIELDS]
    if current is None:
        changed = db.execute(
            'INSERT INTO events (id, updated, "time", mag, place, status, type, net, '
            "longitude, latitude, depth, digest) VALUES "
            "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (*values, digest),
        ).rowcount
        outcome = "inserted"
    else:
        changed = db.execute(
            'UPDATE events SET updated=%s, "time"=%s, mag=%s, place=%s, status=%s, '
            "type=%s, net=%s, longitude=%s, latitude=%s, depth=%s, digest=%s WHERE id=%s",
            (*values[1:], digest, projected["id"]),
        ).rowcount
        outcome = "updated"
    if changed != 1:
        raise ValueError("event row count does not match outcome")
    return outcome, None


def seed(directory):
    records, source = load_snapshot(directory)
    return seed_verified(records, source)


def seed_verified(records, source):
    """Apply a batch after its caller verifies the source and envelope."""
    batch = source["sha256"]
    with connect() as db:
        if not db.execute("SELECT to_regclass('batches') AS name").fetchone()["name"]:
            db.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
        saved = receipt(db, batch)
        if saved is not None:
            return saved
        counts = dict.fromkeys(OUTCOMES, 0)
        rows = []
        for index, record in enumerate(records):
            outcome, reason = apply_record(db, record)
            counts[outcome] += 1
            rows.append(
                (
                    batch,
                    index,
                    feature_id(record),
                    outcome,
                    reason,
                    original_record(record) if reason is not None else None,
                )
            )
        db.execute(
            "INSERT INTO batches VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (batch, json.dumps(source), len(records), *counts.values()),
        )
        with db.cursor() as cursor:
            cursor.executemany("INSERT INTO outcomes VALUES (%s,%s,%s,%s,%s,%s)", rows)
        return receipt(db, batch)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url=URL):
    # A socket timeout alone does not bound total time for a slowly streaming body.
    result = queue.Queue(maxsize=1)

    def download():
        try:
            with build_opener(NoRedirect()).open(url, timeout=TIMEOUT) as response:
                if response.status != 200:
                    raise ValueError(f"unexpected HTTP status: {response.status}")
                length = response.headers.get("Content-Length")
                if length is not None and not 0 <= int(length) <= LIMIT:
                    raise ValueError("USGS response exceeds byte budget")
                raw = response.read(LIMIT)
                if length is None and len(raw) == LIMIT:
                    raise ValueError("cannot confirm complete USGS response within byte budget")
                if length is not None and len(raw) != int(length):
                    raise ValueError("incomplete USGS response")
            result.put((raw, datetime.now(UTC).isoformat()))
        except (OSError, ValueError, HTTPException) as exc:
            result.put(exc)

    threading.Thread(target=download, daemon=True).start()
    try:
        received = result.get(timeout=TIMEOUT)
    except queue.Empty as exc:
        raise TimeoutError("USGS refresh exceeded 30 seconds") from exc
    if isinstance(received, Exception):
        raise received
    return received


def require_policy(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("SOURCE.json provenance mismatch")
    policy = [manifest.get("retrieval_budget"), manifest.get("stale_after_days")]
    expected = [RETRIEVAL_BUDGET, STALE_AFTER_DAYS]
    if json.dumps(policy, sort_keys=True, default=str) != json.dumps(expected, sort_keys=True):
        raise ValueError("SOURCE.json provenance mismatch: expected the current refresh policy")


def require_fresh(source, now):
    require_policy(source)
    retrieved = datetime.fromisoformat(source["retrieved_at"])
    if retrieved.utcoffset() != timedelta(0) or now.utcoffset() != timedelta(0):
        raise ValueError("freshness requires UTC timestamps")
    expires = retrieved + timedelta(days=STALE_AFTER_DAYS)
    if now < retrieved or now >= expires:
        raise ValueError("USGS source timestamp is future-dated or stale")
    return {"retrieved_at": retrieved.isoformat(), "expires_at": expires.isoformat()}


def quota_directory():
    override = os.environ.get("USGS_REFRESH_STATE_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "enterprise-automation-portfolio" / "usgs"


def reserve_attempt(url, now):
    directory = quota_directory()
    directory.mkdir(parents=True, exist_ok=True)
    # Commit the reservation before network I/O; concurrent or failed attempts count.
    with closing(sqlite3.connect(directory / ".usgs-refresh.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS attempts (url TEXT PRIMARY KEY, started REAL NOT NULL)"
        )
        row = db.execute("SELECT started FROM attempts WHERE url = ?", (url,)).fetchone()
        if row and now.timestamp() - row[0] < MIN_INTERVAL_SECONDS:
            raise ValueError("USGS refresh minimum interval has not elapsed")
        db.execute("INSERT OR REPLACE INTO attempts VALUES (?, ?)", (url, now.timestamp()))


def utc_now():
    return datetime.now(UTC)


def refresh(directory, transport=None, *, url=URL, clock=utc_now):
    manifest_path = directory / "SOURCE.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_bytes(), object_pairs_hook=unique_object)
        require_policy(manifest)
        if manifest.get("url") != url:
            raise ValueError("existing snapshot belongs to another USGS query")
    elif (directory / "snapshot.geojson").exists():
        raise ValueError("expected SOURCE.json alongside existing snapshot")
    reserve_attempt(url, clock())
    # Keep a separate destination lock during download and both replacements.
    # SQLite releases it on exit, including a killed refresher.
    with closing(sqlite3.connect(directory / ".usgs-publish.sqlite3", timeout=0)) as lock, lock:
        lock.execute("BEGIN IMMEDIATE")
        return refresh_reserved(directory, transport, url, clock)


def refresh_reserved(directory, transport, url, clock):
    raw, timestamp = fetch(url) if transport is None else transport()
    records = envelope(raw)
    for record in records:
        projection(record)
    source = source_for(raw, len(records), timestamp, url=url)
    require_fresh(source, clock())
    # Stage both files first. A crash between replacements is detectable on seed.
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        stage = Path(staging)
        (stage / "snapshot.geojson").write_bytes(raw)
        (stage / "SOURCE.json").write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")
        load_snapshot(stage, url=url)
        for name in ("snapshot.geojson", "SOURCE.json"):
            (stage / name).replace(directory / name)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true")
    mode.add_argument("--check-freshness", action="store_true")
    mode.add_argument("--inspect", metavar="BATCH_SHA256")
    parser.add_argument("--directory", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        if args.refresh:
            report = refresh(args.directory)
        elif args.check_freshness:
            _, source = load_snapshot(args.directory)
            report = require_fresh(source, datetime.now(UTC))
        elif args.inspect:
            with connect() as db:
                report = receipt(db, args.inspect)
                if report is None:
                    raise ValueError("unknown batch")
        else:
            report = seed(args.directory)
    except (
        KeyError,
        ValueError,
        OSError,
        sqlite3.Error,
        psycopg.Error,
        RecursionError,
        HTTPException,
    ) as exc:
        parser.exit(1, f"USGS pipeline: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    sys.exit(main())
