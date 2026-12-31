import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Literal, TypedDict

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from llama_index.core import SummaryIndex
from llama_index.core.schema import TextNode
from pydantic import BaseModel, ConfigDict, PositiveInt

HERE = Path(__file__).parent
REVIEWER = "revops-reviewer"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Link(Contract):
    case_id: Literal["500000000000001"]


class Invoice(Contract):
    object: Literal["invoice"]
    id: Literal["in_demo"]
    status: Literal["open"]
    attempt_count: Literal[1]
    amount_remaining: PositiveInt
    currency: Literal["usd"]
    metadata: Link


class Data(Contract):
    object: Invoice


class Signal(Contract):
    id: Literal["evt_demo"]
    type: Literal["invoice.payment_failed"]
    livemode: Literal[False]
    data: Data


class Decision(Contract):
    event: str
    digest: str
    reviewer: Literal["revops-reviewer"]
    action: Literal["deny", "approve", "reconcile"]
    outcome: Literal["success", "timeout_after"] = "success"


class State(TypedDict, total=False):
    topic: str
    procedures: list
    citations: list
    status: str


def retrieve(state):
    nodes = [
        TextNode(text=p["instruction"], metadata={k: v for k, v in p.items() if k != "instruction"})
        for p in state["procedures"]
    ]
    hits = SummaryIndex(nodes).as_retriever().retrieve(state["topic"])
    return {
        "citations": [
            dict(hit.node.metadata, instruction=hit.node.text)
            for hit in hits
            if hit.node.metadata["topic"] == state["topic"]
        ]
    }


def classify(state):
    refs = state["citations"]
    supported = (
        len(refs) == 1
        and refs[0]["id"] == "AR-04"
        and refs[0]["section"] == "Critical outage"
        and refs[0]["revision"] > 0
        and refs[0]["instruction"] == "Escalate the linked critical Case; never retry the charge."
    )
    return {"status": "review" if supported else "escalate"}


graph = StateGraph(State)
graph.add_node("lookup", retrieve)
graph.add_node("gate", RunnableLambda(classify))
graph.add_edge(START, "lookup")
graph.add_edge("lookup", "gate")
graph.add_edge("gate", END)
triage = graph.compile()


class Ledger:
    def __init__(self, folder, procedures=HERE / "procedures.json"):
        folder.mkdir(parents=True, exist_ok=True)
        self.procedures = procedures
        self.receiver = folder / "salesforce.db"
        self.db = sqlite3.connect(folder / "billing.db")
        self.db.row_factory = sqlite3.Row
        self.db.executescript((HERE / "metrics.sql").read_text())

    def call(self, action, receipt="", reviewer=""):
        try:
            result = subprocess.run(
                ["node", HERE / "receiver.mjs", self.receiver, action, receipt, reviewer],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except TimeoutExpired as error:
            raise TimeoutError("Receiver timeout") from error
        if result.returncode:
            raise ValueError(
                "RevenueOS refused or unavailable; inspect record revision and receiver"
            )
        return json.loads(result.stdout)

    def case(self, event):
        row = self.db.execute("SELECT * FROM cases WHERE event=?", (event,)).fetchone()
        if not row:
            return None
        return dict(row, proposal=json.loads(row["proposal"]), receipt=json.loads(row["receipt"]))

    def evidence(self, signal):
        procedures = json.loads(self.procedures.read_text())
        result = triage.invoke({"topic": signal["type"], "procedures": procedures})
        return dict(
            signal=signal,
            corpus=digest(procedures),
            citations=result["citations"],
            reviewer=REVIEWER,
            status=result["status"],
            policy=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        )

    def intake(self, signal: Signal):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous = self.case(signal.id)
            if previous:
                if digest(previous["proposal"]["signal"]) != digest(signal.model_dump()):
                    raise ValueError("Conflicting delivery")
                self.db.execute(
                    "UPDATE cases SET deliveries=deliveries+1 WHERE event=?", (signal.id,)
                )
            else:
                proposal = self.evidence(signal.model_dump())
                receipt = self.call("prepare")
                if (
                    receipt["status"] != "pending_review"
                    or receipt["recordId"] != signal.data.object.metadata.case_id
                ):
                    raise ValueError("No matching Case proposal")
                proposal["intent"] = {
                    k: receipt[k]
                    for k in ("receiptId", "before", "patch", "expectedRevision", "sourceHash")
                }
                self.db.execute(
                    "INSERT INTO cases(event,invoice,proposal,digest,status,receipt) VALUES(?,?,?,?,?,?)",
                    (
                        signal.id,
                        signal.data.object.id,
                        json.dumps(proposal),
                        digest(proposal),
                        proposal["status"],
                        json.dumps(receipt),
                    ),
                )
        return self.case(signal.id)

    def decide(self, d: Decision):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.case(d.event)
            if not row or row["digest"] != d.digest or digest(row["proposal"]) != d.digest:
                raise ValueError("Proposal mismatch")
            if d.action == "reconcile":
                if row["status"] not in ("approved", "uncertain", "completed"):
                    raise ValueError("No uncertain receipt")
            elif row["decision"]:
                if row["decision"] != d.model_dump_json():
                    raise ValueError("Decision already recorded")
            else:
                if row["status"] != "review":
                    raise ValueError("Escalation required")
                if d.action == "approve":
                    p = row["proposal"]
                    if self.evidence(p["signal"]) != {k: v for k, v in p.items() if k != "intent"}:
                        raise ValueError("Procedure or policy changed")
                self.db.execute(
                    "UPDATE cases SET decision=?, status=? WHERE event=?",
                    (d.model_dump_json(), "denied" if d.action == "deny" else "approved", d.event),
                )

        # Commit authorization before crossing the receiver boundary. Resume on identical POST.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.case(d.event)
            if row["status"] == "approved" or (
                row["status"] == "uncertain" and d.action == "reconcile"
            ):
                proposal = row["proposal"]
                intent = proposal["intent"]["receiptId"]
                if d.action == "reconcile":
                    # RevenueOS only reconciles a saved effect, never dispatches.
                    receipt = self.call("reconcile", intent)
                else:
                    receipt = self.call("inspect", intent)
                    if receipt["status"] not in ("uncertain", "completed"):
                        expected = {k: v for k, v in proposal.items() if k != "intent"}
                        if self.evidence(proposal["signal"]) != expected:
                            raise ValueError("Stale approval")
                        receipt = self.call(d.outcome, intent, d.reviewer)
                self.db.execute(
                    "UPDATE cases SET status=?, receipt=? WHERE event=?",
                    (receipt["status"], json.dumps(receipt), d.event),
                )
        return self.case(d.event)
