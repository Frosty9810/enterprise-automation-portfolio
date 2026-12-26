"""Command line entry point and SQLite queue ledger for one local incident."""

import argparse
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from app.triage import Grounded, Incident, Proposal, Review, canonical, digest, propose

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SCHEMA = """
CREATE TABLE IF NOT EXISTS proposal (
    slot INTEGER PRIMARY KEY CHECK (slot = 1),
    digest TEXT NOT NULL, payload TEXT NOT NULL, source_path TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review (
    slot INTEGER PRIMARY KEY REFERENCES proposal(slot),
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS queue (
    slot INTEGER PRIMARY KEY REFERENCES review(slot),
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY,
    kind TEXT NOT NULL UNIQUE, payload TEXT NOT NULL
);
"""


@contextmanager
def ledger(path: Path):
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def audit(db, kind, payload):
    db.execute("INSERT INTO audit(kind, payload) VALUES (?, ?)", (kind, canonical(payload)))


def read_state(db):
    row = db.execute("SELECT digest, payload FROM proposal WHERE slot = 1").fetchone()
    review = db.execute("SELECT payload FROM review WHERE slot = 1").fetchone()
    effect = db.execute("SELECT payload FROM queue WHERE slot = 1").fetchone()
    return {
        "proposal_digest": row[0] if row else None,
        "proposal": json.loads(row[1]) if row else None,
        "review": json.loads(review[0]) if review else None,
        "effect": json.loads(effect[0]) if effect else None,
        "audit": [
            {"seq": seq, "kind": kind, **json.loads(payload)}
            for seq, kind, payload in db.execute(
                "SELECT seq, kind, payload FROM audit ORDER BY seq"
            )
        ],
    }


def prepare(db, incident_file, source, provider):
    incident = Incident.model_validate_json(incident_file.read_bytes())
    source = source.resolve()
    payload = propose(incident, source, provider).model_dump(mode="json")
    encoded = canonical(payload)
    fingerprint = digest(encoded.encode("utf-8"))
    saved = read_state(db)
    if saved["proposal"] is not None:
        if (
            saved["proposal_digest"] == fingerprint
            and saved["proposal"] == payload
            and recorded_source(db) == source
        ):
            return saved
        raise ValueError("workspace already contains a different proposal")
    db.execute("INSERT INTO proposal VALUES (1, ?, ?, ?)", (fingerprint, encoded, str(source)))
    audit(db, "proposed", {"proposal_digest": fingerprint, "status": payload["decision"]["status"]})
    return read_state(db)


def checked_proposal(state, fingerprint):
    payload = state["proposal"]
    if (
        payload is None
        or state["proposal_digest"] != fingerprint
        or digest(canonical(payload).encode("utf-8")) != fingerprint
    ):
        raise ValueError("proposal digest mismatch")
    proposal = Proposal.model_validate_json(canonical(payload))
    if not isinstance(proposal.decision, Grounded):
        raise ValueError(f"escalation required: {proposal.decision.reason}")
    return proposal


def recorded_source(db):
    return Path(db.execute("SELECT source_path FROM proposal WHERE slot = 1").fetchone()[0])


def require_current(db, proposal, source):
    expected = recorded_source(db)
    if source.resolve() != expected:
        raise ValueError("runbook source path differs from the proposal")
    if digest(expected.read_bytes()) != proposal.source_sha256:
        raise ValueError("stale source: runbook content changed")


def review_proposal(db, review: Review, source):
    state = read_state(db)
    proposal = checked_proposal(state, review.proposal_digest)
    payload = review.model_dump()
    if state["review"] is not None:
        if state["review"] != payload:
            raise ValueError("conflicting review already recorded")
        return state
    require_current(db, proposal, source)
    db.execute("INSERT INTO review VALUES (1, ?)", (canonical(payload),))
    audit(db, "reviewed", payload)
    return read_state(db)


def apply(db, fingerprint, source):
    state = read_state(db)
    proposal = checked_proposal(state, fingerprint)
    review = state["review"]
    if (
        review is None
        or review["decision"] != "approve"
        or review["proposal_digest"] != fingerprint
    ):
        raise ValueError("explicit approval of this proposal is required")
    if state["effect"] is not None:
        return state["effect"]
    require_current(db, proposal, source)
    payload = {
        "effect_id": f"queue:{proposal.incident.incident_id}",
        "incident_id": proposal.incident.incident_id,
        "queue": proposal.decision.action.queue,
        "proposal_digest": fingerprint,
        "source_sha256": proposal.source_sha256,
    }
    db.execute("INSERT INTO queue VALUES (1, ?)", (canonical(payload),))
    audit(db, "enqueued", payload)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--runbooks", type=Path, default=FIXTURES / "runbooks.json")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_cmd = commands.add_parser("propose")
    prepare_cmd.add_argument("--incident", type=Path, default=FIXTURES / "incident.json")
    prepare_cmd.add_argument("--provider", type=Path, default=FIXTURES / "provider.json")
    commands.add_parser("show")
    review_cmd = commands.add_parser("review")
    apply_cmd = commands.add_parser("apply")
    for command in (review_cmd, apply_cmd):
        command.add_argument("--digest", required=True)
    review_cmd.add_argument("--reviewer", required=True)
    review_cmd.add_argument("--decision", required=True, choices=("approve", "deny"))
    args = parser.parse_args()
    try:
        with ledger(args.db) as db:
            if args.command == "propose":
                result = prepare(db, args.incident, args.runbooks, args.provider)
            elif args.command == "show":
                result = read_state(db)
            elif args.command == "review":
                decision = Review(
                    proposal_digest=args.digest, reviewer=args.reviewer, decision=args.decision
                )
                result = review_proposal(db, decision, args.runbooks)
            else:
                result = apply(db, args.digest, args.runbooks)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
