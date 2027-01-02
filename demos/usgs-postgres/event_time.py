"""Apply a bounded USGS catalog backfill and report current UTC event days."""

import argparse
import json
import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from http.client import HTTPException

import pipeline as p
import psycopg

DAY_MS = 86_400_000
EPOCH = date(1970, 1, 1)
FEBRUARY_URL = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
    "&starttime=2025-02-01&endtime=2025-03-01&minmagnitude=6&orderby=time-asc&limit=100"
)
WINDOWS = {
    "january": (date(2025, 1, 1), date(2025, 2, 1), p.ROOT, p.URL),
    "february": (date(2025, 2, 1), date(2025, 3, 1), p.ROOT / "february", FEBRUARY_URL),
}


def day_number(day):
    return (day - EPOCH).days


def check_window(records, start, end):
    low, high = day_number(start) * DAY_MS, day_number(end) * DAY_MS
    for i, record in enumerate(records):
        projected = p.projection(record)
        if not low <= projected["time"] < high:
            raise ValueError(f"record {i} is outside the UTC occurrence window")
        if projected["mag"] is None or Decimal(projected["mag"]) < 6:
            raise ValueError(f"record {i} is outside the catalog magnitude filter")


def backfill(window, *, apply=False):
    start, end, directory, url = WINDOWS[window]
    records, source = p.load_snapshot(directory, url=url)
    check_window(records, start, end)
    result = {
        "mode": "apply" if apply else "preview",
        "start_inclusive": start.isoformat(),
        "end_exclusive": end.isoformat(),
        "source": source,
    }
    if apply:
        result["receipt"] = p.seed_verified(records, source)
    return result


def refresh_window(window):
    start, end, directory, url = WINDOWS[window]

    def transport():
        raw, timestamp = p.fetch(url)
        check_window(p.envelope(raw), start, end)
        return raw, timestamp

    return p.refresh(directory, transport, url=url)


def daily_report(start, end):
    days = (end - start).days
    if not 1 <= days <= 62:
        raise ValueError("report window must contain between 1 and 62 UTC days")
    low, high = day_number(start) * DAY_MS, day_number(end) * DAY_MS
    with p.connect() as db:
        rows = db.execute(
            """
            SELECT floor("time"::numeric / 86400000)::bigint AS day_number,
                   count(*) AS events, count(mag) AS measured, max(mag) AS max_magnitude
            FROM events
            WHERE "time" >= %s AND "time" < %s
            GROUP BY 1
            """,
            (low, high),
        ).fetchall()
    by_day = {row["day_number"]: row for row in rows}
    result = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        row = by_day.get(day_number(day))
        maximum = row["max_magnitude"] if row else None
        result.append(
            {
                "day": day.isoformat(),
                "events": row["events"] if row else 0,
                "measured": row["measured"] if row else 0,
                "max_magnitude": p.measurement(maximum, "mag") if maximum is not None else None,
            }
        )
    return {
        "start_inclusive": start.isoformat(),
        "end_exclusive": end.isoformat(),
        "events": sum(row["events"] for row in result),
        "days": result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    batch = commands.add_parser("backfill")
    batch.add_argument("window", choices=WINDOWS)
    batch.add_argument(
        "--apply", action="store_true", help="write the verified batch to PostgreSQL"
    )
    report = commands.add_parser("report")
    report.add_argument("start", type=date.fromisoformat)
    report.add_argument("end", type=date.fromisoformat)
    refresh = commands.add_parser("refresh")
    refresh.add_argument("window", choices=WINDOWS)
    freshness = commands.add_parser("check-freshness")
    freshness.add_argument("window", choices=WINDOWS)
    args = parser.parse_args()
    try:
        if args.command == "backfill":
            result = backfill(args.window, apply=args.apply)
        elif args.command == "check-freshness":
            _, _, directory, url = WINDOWS[args.window]
            _, source = p.load_snapshot(directory, url=url)
            result = p.require_fresh(source, p.utc_now())
        elif args.command == "report":
            result = daily_report(args.start, args.end)
        else:
            result = refresh_window(args.window)
    except (
        KeyError,
        ValueError,
        OSError,
        sqlite3.Error,
        psycopg.Error,
        RecursionError,
        HTTPException,
    ) as exc:
        parser.exit(1, f"USGS event time: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
