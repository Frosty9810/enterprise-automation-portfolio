"""Offline LangGraph triage with a verified diagnosis and a reviewable queue intent."""

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

Text = Annotated[str, Field(min_length=1)]
Revision = Annotated[int, Field(gt=0)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Finding = Literal["partner_timeout", "invalid_credentials"]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Incident(Contract):
    incident_id: Text
    symptom: Text
    topic: Text
    expected_revision: Revision


class Citation(Contract):
    runbook_id: Text
    revision: Revision
    section: Text
    quote: Text


class Diagnosis(Contract):
    finding: Finding
    citation: Citation


class Runbook(Contract):
    topic: Text
    finding: Finding
    citation: Citation


class QueueIntent(Contract):
    queue: Literal["integration-oncall"]


class Grounded(Contract):
    status: Literal["pending_review"] = "pending_review"
    diagnosis: Diagnosis
    action: QueueIntent = QueueIntent(queue="integration-oncall")


class Escalation(Contract):
    status: Literal["escalate"] = "escalate"
    reason: Literal[
        "missing_evidence",
        "stale_evidence",
        "conflicting_evidence",
        "invalid_provider_output",
        "unsupported_diagnosis",
    ]


class Proposal(Contract):
    incident: Incident
    source_sha256: Digest
    provider_sha256: Digest
    evidence: tuple[Runbook, ...]
    decision: Annotated[Grounded | Escalation, Field(discriminator="status")]


class Review(Contract):
    proposal_digest: Digest
    reviewer: Text
    decision: Literal["approve", "deny"]


class GraphState(TypedDict, total=False):
    evidence: tuple[Runbook, ...]
    decision: Grounded | Escalation


RUNBOOKS = TypeAdapter(list[Runbook], config=ConfigDict(strict=True))


def verify(incident: Incident, evidence: tuple[Runbook, ...], response: bytes):
    """Adapt applied-ai-evals/lab.py::verify: gate evidence, parse, match exactly."""
    if not evidence:
        return Escalation(reason="missing_evidence")
    latest = max(row.citation.revision for row in evidence)
    if latest != incident.expected_revision:
        return Escalation(reason="stale_evidence")
    current = [row for row in evidence if row.citation.revision == latest]
    if any(row != current[0] for row in current[1:]):
        return Escalation(reason="conflicting_evidence")
    try:
        diagnosis = Diagnosis.model_validate_json(response)
    except ValidationError:
        return Escalation(reason="invalid_provider_output")
    selected = current[0]
    if diagnosis.citation != selected.citation or diagnosis.finding != selected.finding:
        return Escalation(reason="unsupported_diagnosis")
    return Grounded(diagnosis=diagnosis)


def propose(incident: Incident, source: Path, fixture: Path) -> Proposal:
    source_bytes = source.read_bytes()
    runbooks = RUNBOOKS.validate_json(source_bytes)
    response = fixture.read_bytes()

    def retrieve(_state: GraphState) -> GraphState:
        return {"evidence": tuple(row for row in runbooks if row.topic == incident.topic)}

    def diagnose(state: GraphState) -> GraphState:
        return {"decision": verify(incident, state["evidence"], response)}

    graph = StateGraph(GraphState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("diagnose", diagnose)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "diagnose")
    graph.add_edge("diagnose", END)
    with tracing_context(enabled=False):
        result = graph.compile().invoke({})
    return Proposal(
        incident=incident,
        source_sha256=digest(source_bytes),
        provider_sha256=digest(response),
        evidence=result["evidence"],
        decision=result["decision"],
    )
