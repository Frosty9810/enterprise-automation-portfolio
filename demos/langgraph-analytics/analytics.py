"""Run a local, restartable LangGraph workflow over a verified USGS catalog."""

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal, TypedDict
from uuid import UUID, uuid4

import psycopg
from langchain_core.tools import tool
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent / "usgs-postgres"
VERSION = 1
EARLIEST = date(2025, 1, 1)
EXCLUSIVE_END = date(2025, 2, 1)
REVIEW_DAYS = 7
QUERY = (
    "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
    "&starttime=2025-01-01&endtime=2025-02-01&minmagnitude=6&orderby=time-asc&limit=100"
)


class State(TypedDict, total=False):
    version: int
    snapshot: str
    intent: Literal["count", "daily"]
    start: str
    end: str
    decision: str
    status: str
    trace: list[str]
    result: dict


@dataclass(frozen=True)
class Catalog:
    digest: str
    entries: tuple[tuple[str, date], ...]


def load_catalog(directory):
    with (directory / "snapshot.geojson").open("rb") as snapshot:
        raw = snapshot.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("USGS snapshot exceeds the size limit")
    manifest = json.loads((directory / "SOURCE.json").read_bytes())
    digest = hashlib.sha256(raw).hexdigest()
    if (
        not isinstance(manifest, dict)
        or manifest.get("sha256") != digest
        or manifest.get("url") != QUERY
    ):
        raise ValueError("USGS manifest does not match its snapshot and approved query")
    doc = json.loads(raw)
    features = doc.get("features") if isinstance(doc, dict) else None
    if (
        not isinstance(features, list)
        or doc.get("type") != "FeatureCollection"
        or not 1 <= len(features) < 100
        or manifest.get("feature_count") != len(features)
    ):
        raise ValueError("unexpected USGS feature count or envelope")
    rows = {}
    for feature in features:
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError("invalid USGS feature")
        name = feature["id"]
        millis = feature["properties"]["time"]
        if not isinstance(name, str) or not name or name in rows or type(millis) is not int:
            raise ValueError("invalid or duplicate USGS feature")
        day = (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=millis)).date()
        if not EARLIEST <= day < EXCLUSIVE_END:
            raise ValueError("USGS feature is outside the historical window")
        rows[name] = day
    return Catalog(digest, tuple(sorted(rows.items())))


def connect(dsn):
    return psycopg.connect(dsn, connect_timeout=5)


def prepare(dsn, catalog):
    with connect(dsn) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS analytics_events (
                snapshot text NOT NULL,
                event_id text NOT NULL,
                occurred_on date NOT NULL,
                PRIMARY KEY (snapshot, event_id)
            );
            """)
        with db.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO analytics_events VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                [(catalog.digest, event_id, day) for event_id, day in catalog.entries],
            )


def dates(start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if not EARLIEST <= first < last <= EXCLUSIVE_END:
        raise ValueError("use an increasing half-open interval inside January 2025 UTC")
    return first, last


def advance(state, node, **fields):
    return {"trace": [*state.get("trace", []), node], **fields}


def report_tools(dsn, catalog):
    def read(start, end, daily):
        lower, upper = dates(start, end)
        with connect(dsn) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            db.execute("SET LOCAL statement_timeout = '2s'")
            evidence = db.execute(
                "SELECT event_id, occurred_on FROM analytics_events WHERE snapshot = %s "
                "ORDER BY event_id LIMIT 100",
                (catalog.digest,),
            ).fetchall()
            # Compare by Python string order. Locale order is not part of the contract.
            if tuple(sorted(evidence)) != catalog.entries:
                raise ValueError("warehouse projection does not match the pinned snapshot")
            if daily:
                return db.execute(
                    "SELECT occurred_on, count(*) FROM analytics_events "
                    "WHERE snapshot = %s AND occurred_on >= %s AND occurred_on < %s "
                    "GROUP BY occurred_on ORDER BY occurred_on LIMIT 31",
                    (catalog.digest, lower, upper),
                ).fetchall()
            return db.execute(
                "SELECT count(*) FROM analytics_events "
                "WHERE snapshot = %s AND occurred_on >= %s AND occurred_on < %s",
                (catalog.digest, lower, upper),
            ).fetchone()[0]

    @tool
    def event_count(start: str, end: str) -> dict:
        """Count January catalog events in a bounded half-open UTC interval."""
        return {"count": read(start, end, False)}

    @tool
    def events_by_day(start: str, end: str) -> dict:
        """Get nonempty UTC day counts for January catalog events."""
        return {"rows": {day.isoformat(): count for day, count in read(start, end, True)}}

    return event_count, events_by_day


def build_graph(dsn, catalog, saver):
    count_tool, daily_tool = report_tools(dsn, catalog)

    def route(state):
        first, last = dates(state["start"], state["end"])
        if state["intent"] == "count":
            return "count"
        return "review" if (last - first).days > REVIEW_DAYS else "daily"

    def review(state):
        decision = interrupt(
            {
                "reason": "daily report exceeds seven days",
                "start": state["start"],
                "end_exclusive": state["end"],
                "source_sha256": state["snapshot"],
                "choices": ["approve", "deny"],
            }
        )
        if decision not in ("approve", "deny"):
            raise ValueError("review decision must be approve or deny")
        return advance(
            state,
            "review",
            decision=decision,
            status="denied" if decision == "deny" else "reviewed",
        )

    def invoke_tool(state, selected, label):
        try:
            result = selected.invoke({"start": state["start"], "end": state["end"]})
        except psycopg.Error:
            return advance(
                state, label, status="needs_operator", result={"reason": "warehouse_error"}
            )
        except ValueError:
            return advance(
                state, label, status="needs_operator", result={"reason": "catalog_mismatch"}
            )
        return advance(state, label, status="complete", result=result)

    def count(state):
        return invoke_tool(state, count_tool, "event_count")

    def daily_query(state):
        return invoke_tool(state, daily_tool, "events_by_day")

    def fill_days(state):
        if state["status"] != "complete":
            return state
        lower, upper = dates(state["start"], state["end"])
        rows = state["result"]["rows"]
        days = []
        for offset in range((upper - lower).days):
            day = (lower + timedelta(days=offset)).isoformat()
            days.append({"day": day, "count": rows.get(day, 0)})
        return advance(
            state, "fill_days", result={"count": sum(row["count"] for row in days), "days": days}
        )

    daily = StateGraph(State)
    daily.add_node("query", daily_query)
    daily.add_node("fill_days", fill_days)
    daily.add_edge(START, "query")
    daily.add_edge("query", "fill_days")
    daily.add_edge("fill_days", END)

    graph = StateGraph(State)
    graph.add_node("count", count)
    graph.add_node("review", review)
    graph.add_node("daily", daily.compile())
    graph.add_conditional_edges(START, route, ["count", "review", "daily"])
    graph.add_conditional_edges(
        "review", lambda state: "daily" if state["decision"] == "approve" else END, ["daily", END]
    )
    graph.add_edge("count", END)
    graph.add_edge("daily", END)
    return graph.compile(checkpointer=saver)


def inspect(graph, config):
    checkpoint = graph.get_state(config)
    if not checkpoint.values:
        raise ValueError("unknown run")
    pending = [pause.value for task in checkpoint.tasks for pause in task.interrupts]
    report = {
        "thread_id": config["configurable"]["thread_id"],
        **checkpoint.values,
        "pending": pending,
    }
    if pending:
        report["status"] = "waiting_review"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("prepare")
    start = subs.add_parser("start")
    start.add_argument("intent", choices=["count", "daily"])
    start.add_argument("start")
    start.add_argument("end")
    status = subs.add_parser("status")
    status.add_argument("thread_id", type=UUID)
    resume = subs.add_parser("resume")
    resume.add_argument("thread_id", type=UUID)
    resume.add_argument("decision", choices=["approve", "deny"])
    args = parser.parse_args()
    try:
        dsn = os.environ["DATABASE_URL"]
        catalog = load_catalog(SOURCE)
        with tracing_context(enabled=False), PostgresSaver.from_conn_string(dsn) as saver:
            if args.action == "prepare":
                saver.setup()
                prepare(dsn, catalog)
                result = {"source_sha256": catalog.digest, "rows": len(catalog.entries)}
            else:
                graph = build_graph(dsn, catalog, saver)
                thread_id = str(uuid4() if args.action == "start" else args.thread_id)
                config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 12}
                if args.action == "start":
                    first, last = dates(args.start, args.end)
                    graph.invoke(
                        {
                            "version": VERSION,
                            "snapshot": catalog.digest,
                            "intent": args.intent,
                            "start": first.isoformat(),
                            "end": last.isoformat(),
                            "trace": [],
                            "status": "running",
                        },
                        config,
                    )
                if args.action == "resume":
                    paused = inspect(graph, config)
                    if not paused["pending"]:
                        raise ValueError("run has no pending review")
                    if paused["version"] != VERSION or paused["snapshot"] != catalog.digest:
                        raise ValueError("run version or snapshot changed; start a fresh review")
                    graph.invoke(Command(resume=args.decision), config)
                result = inspect(graph, config)
    except (KeyError, TypeError, OverflowError, OSError, ValueError, psycopg.Error) as exc:
        parser.exit(1, f"analytics workflow: {exc}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    sys.exit(main())
