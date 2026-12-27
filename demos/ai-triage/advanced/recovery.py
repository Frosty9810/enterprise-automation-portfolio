"""One synthetic incident and one durable tool reservation per SQLite workspace."""

import asyncio
from contextvars import Context
from pathlib import Path
from typing import Literal, TypedDict

from app.__main__ import ledger, prepare, read_state
from app.triage import RUNBOOKS, Contract, Incident, Runbook, Text, canonical, digest, verify
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import ToolAnnotations

TOOL = "lookup_runbook"
CONFIG = {"configurable": {"thread_id": "triage-v1"}}
SCHEMA = """
CREATE TABLE IF NOT EXISTS binding(slot INTEGER PRIMARY KEY CHECK(slot=1), inputs TEXT);
CREATE TABLE IF NOT EXISTS reservation(slot INTEGER PRIMARY KEY CHECK(slot=1), request TEXT);
CREATE TABLE IF NOT EXISTS invocation(seq INTEGER PRIMARY KEY, arguments TEXT);
"""


class Arguments(Contract):
    topic: Text
    runbook_id: Text


class Grant(Arguments):
    principal: Text
    tool: Text


class Policy(Contract):
    version: Literal[1]
    grants: list[Grant]


class Evidence(Contract):
    rows: list[Runbook]


class State(TypedDict, total=False):
    binding: str
    evidence: dict
    decision: dict
    proposal_digest: str


async def call(db_path, request, corpus):
    server = FastMCP("local-runbooks")

    @server.tool(
        name=TOOL,
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
    )
    async def lookup_runbook(topic: str, runbook_id: str) -> Evidence:
        """Read only the named runbook within one topic."""
        with ledger(db_path) as db:
            db.execute(
                "INSERT INTO invocation(arguments) VALUES (?)",
                (canonical(dict(topic=topic, runbook_id=runbook_id)),),
            )
        return Evidence(
            rows=[
                row
                for row in corpus
                if row.topic == topic and row.citation.runbook_id == runbook_id
            ]
        )

    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool(
            request.tool, request.model_dump(include={"topic", "runbook_id"})
        )
    if result.isError:
        raise ValueError("MCP lookup failed")
    return result.structuredContent


def run(db_path: Path, command, incident_path, source, provider, policy_path, request: Grant):
    files = [incident_path, source, provider, policy_path]
    raw = [path.read_bytes() for path in files]
    incident = Incident.model_validate_json(raw[0])
    policy = Policy.model_validate_json(raw[3])
    if request.tool != TOOL or request.topic != incident.topic or request not in policy.grants:
        raise PermissionError("tool or scope denied")
    corpus = RUNBOOKS.validate_json(raw[1])
    expected = [row for row in corpus if row.topic == request.topic]
    # Never hide a conflicting or newer revision under another runbook ID.
    if any(row.citation.runbook_id != request.runbook_id for row in expected):
        raise PermissionError("topic exceeds granted runbook")
    inputs = canonical(
        {
            "version": 1,
            "budget": 1,
            "request": request.model_dump(),
            "files": [
                (str(path.resolve()), digest(data)) for path, data in zip(files, raw, strict=True)
            ],
        }
    )
    binding = digest(inputs.encode())

    def lookup(state: State):
        with ledger(db_path) as db:
            if not db.execute(
                "INSERT OR IGNORE INTO reservation VALUES (1,?)", (canonical(request.model_dump()),)
            ).rowcount:
                raise ValueError("tool budget exhausted")
        evidence = asyncio.run(call(db_path, request, corpus))
        checked(evidence)
        return {"evidence": evidence}

    def checked(evidence):
        rows = Evidence.model_validate(evidence).rows
        if rows != expected:
            raise ValueError("unsupported MCP evidence")
        return verify(incident, tuple(rows), raw[2]).model_dump(mode="json")

    def diagnose(state: State):
        return {"decision": checked(state["evidence"])}

    def handoff(state: State):
        with ledger(db_path) as db:
            # Keep the nested medium graph out of the outer checkpoint namespace.
            saved = Context().run(prepare, db, incident_path, source, provider)
            proposal = saved["proposal"]
            if (
                proposal["incident"] != incident.model_dump()
                or proposal["source_sha256"] != digest(raw[1])
                or proposal["provider_sha256"] != digest(raw[2])
                or proposal["evidence"] != state["evidence"]["rows"]
                or proposal["decision"] != state["decision"]
            ):
                raise ValueError("proposal changed during handoff")
            return {"proposal_digest": saved["proposal_digest"]}

    graph = StateGraph(State)
    graph.add_sequence([lookup, diagnose, handoff])
    graph.add_edge(START, "lookup")
    graph.add_edge("handoff", END)
    with tracing_context(enabled=False), SqliteSaver.from_conn_string(str(db_path)) as saver:
        workflow = graph.compile(checkpointer=saver, interrupt_after=["lookup", "diagnose"])
        snapshot = workflow.get_state(CONFIG)
        with ledger(db_path) as db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            saved = db.execute("SELECT inputs FROM binding").fetchone()
            if command == "start":
                if saved or snapshot.values or read_state(db)["proposal"]:
                    raise ValueError("workspace already started")
                db.execute("INSERT INTO binding VALUES (1,?)", (inputs,))
                initial = {"binding": binding}
            else:
                state = snapshot.values
                if saved != (inputs,) or state.get("binding") != binding:
                    raise ValueError("missing checkpoint or changed inputs")
                if snapshot.next not in [("lookup",), ("diagnose",), ("handoff",)]:
                    raise ValueError("no pending recovery")
                if snapshot.next != ("lookup",):
                    decision = checked(state.get("evidence"))
                    if snapshot.next == ("handoff",) and decision != state.get("decision"):
                        raise ValueError("checkpoint decision mismatch")
                initial = None
        workflow.invoke(initial, CONFIG, durability="sync")
        snapshot = workflow.get_state(CONFIG)
        with ledger(db_path) as db:
            return {
                "checkpoint": snapshot.config["configurable"]["checkpoint_id"],
                "next": snapshot.next,
                "attempts": db.execute("SELECT count(*) FROM reservation").fetchone()[0],
                "calls": db.execute("SELECT count(*) FROM invocation").fetchone()[0],
                **snapshot.values,
            }
