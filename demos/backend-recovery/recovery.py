"""Sequential local operator CLI. One command per process."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

COORD = Path("coordinator.db")
PENDING = {"dispatching", "uncertain"}
LIMIT = 3
DECISIONS = {"approve", "cancel", "dispatch", "replay"}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def label(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", value):
        raise argparse.ArgumentTypeError("expected a synthetic label")
    return value


@contextmanager
def transaction(path, *, create=False, read=False):
    mode = "rwc" if create else "ro" if read else "rw"
    with (
        closing(
            sqlite3.connect(f"{path.absolute().as_uri()}?mode={mode}", uri=True, timeout=1)
        ) as db,
        db,
    ):
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
        yield db


def initialize(path):
    if path.exists() or COORD.exists() or path == COORD.resolve():
        raise ValueError("use fresh separate files")
    with transaction(path, create=True) as db:
        db.execute("CREATE TABLE destination(instance TEXT PRIMARY KEY) STRICT")
        db.execute("INSERT INTO destination VALUES(?)", (uuid4().hex,))
        db.execute("""CREATE TABLE receipts(
            id TEXT PRIMARY KEY, request TEXT NOT NULL, digest TEXT NOT NULL) STRICT""")
        db.execute("""CREATE TABLE effects(
            id TEXT PRIMARY KEY REFERENCES receipts(id), payload TEXT NOT NULL) STRICT""")
    with transaction(COORD, create=True) as db:
        db.execute("""CREATE TABLE operations(
            id TEXT PRIMARY KEY, request TEXT NOT NULL, digest TEXT NOT NULL,
            path TEXT NOT NULL, instance TEXT NOT NULL, state TEXT NOT NULL,
            state_version INTEGER NOT NULL, attempts INTEGER CHECK(attempts BETWEEN 0 AND 3)
            ) STRICT""")
        db.execute("""CREATE TABLE audit(
            seq INTEGER PRIMARY KEY, id TEXT, action TEXT, reason TEXT,
            state TEXT, state_version INTEGER, attempts INTEGER, decision_id TEXT) STRICT""")


def ensure_audit_schema():
    # Preserve read-only opens after the one-time upgrade. Recheck under the write lock.
    def has_decision_id(db):
        return any(col["name"] == "decision_id" for col in db.execute("PRAGMA table_info(audit)"))

    with transaction(COORD, read=True) as db:
        if has_decision_id(db):
            return
    with transaction(COORD) as db:
        if not has_decision_id(db):
            db.execute("ALTER TABLE audit ADD COLUMN decision_id TEXT")


def lookup(db, key):
    return db.execute("SELECT * FROM operations WHERE id=?", (key,)).fetchone()


def record(db, args, reason, state=None):
    if state:
        db.execute(
            """UPDATE operations SET state=?, state_version=state_version+1,
            attempts=attempts+? WHERE id=?""",
            (state, int(state == "dispatching"), args.key),
        )
    row = lookup(db, args.key)
    db.execute(
        """INSERT INTO audit(id,action,reason,state,state_version,attempts,decision_id)
        VALUES(?,?,?,?,?,?,?)""",
        (
            args.key,
            args.action,
            reason,
            row["state"],
            row["state_version"],
            row["attempts"],
            getattr(args, "decision_id", None),
        ),
    )
    return dict(row, reason=reason)


def propose(args):
    request = canonical(
        dict(
            version=1,
            tenant=args.tenant,
            provider=args.provider,
            operation_id=args.operation_id,
            label=args.label,
        )
    )
    digest = hashlib.sha256(request.encode()).hexdigest()
    with transaction(COORD, read=True) as db:
        prior = lookup(db, args.key)
    if prior:
        with transaction(COORD) as db:
            same = prior["request"] == request and prior["path"] == str(args.destination)
            return record(db, args, "duplicate" if same else "identity_conflict")
    with transaction(args.destination, read=True) as db:
        instance = instance_id(db)
    with transaction(COORD) as db:
        db.execute(
            "INSERT INTO operations VALUES(?,?,?,?,?,'proposed',1,0)",
            (args.key, request, digest, str(args.destination), instance),
        )
        return record(db, args, "proposed")


def instance_id(db):
    rows = db.execute("SELECT instance FROM destination").fetchall()
    if len(rows) != 1 or not re.fullmatch("[0-9a-f]{32}", str(rows[0][0])):
        raise ValueError("invalid instance")
    return rows[0][0]


def destination(args, row, *, write=False):
    """Read both halves in one snapshot; recheck inside the destination write lock."""
    if str(args.destination) != row["path"]:
        return "wrong_path"
    try:
        with transaction(args.destination, read=not write) as db:
            if instance_id(db) != row["instance"]:
                return "wrong_instance"
            key = row["id"]
            receipt = db.execute("SELECT * FROM receipts WHERE id=?", (key,)).fetchone()
            effect = db.execute("SELECT * FROM effects WHERE id=?", (key,)).fetchone()
            label_value = json.loads(row["request"])["label"]
            payload = canonical({"label": label_value})
            expected = (key, row["request"], row["digest"])
            if receipt or effect:
                if (
                    receipt
                    and tuple(receipt) == expected
                    and effect
                    and tuple(effect) == (key, payload)
                ):
                    return "intact"
                return "inconsistent"
            if not write:
                return "absent"
            if label_value == "REFUSE":
                return "destination_refused"
            db.execute("INSERT INTO receipts VALUES(?,?,?)", expected)
            db.execute("INSERT INTO effects VALUES(?,?)", (key, payload))
            if tuple(
                db.execute("SELECT * FROM receipts WHERE id=?", (key,)).fetchone() or ()
            ) != expected or tuple(
                db.execute("SELECT * FROM effects WHERE id=?", (key,)).fetchone() or ()
            ) != (key, payload):
                raise sqlite3.IntegrityError("destination did not persist exact pair")
            return "written"
    except (sqlite3.Error, ValueError, OSError):
        return "unavailable"


def settle(args, row, result):
    with transaction(COORD) as db:
        if result == "written":
            return record(db, args, "acknowledged_commit", "committed")
        if result == "intact":
            return record(db, args, "reconciled_commit", "committed")
        if result == "destination_refused":
            return record(db, args, result, "rejected")
        return record(db, args, result, "uncertain" if row["state"] == "dispatching" else None)


def crash(point):
    if os.getenv("RECOVERY_TEST_EXIT") == point:
        os._exit(77)


def execute(args):
    if args.action == "init":
        initialize(args.destination)
        return {"reason": "initialized"}
    ensure_audit_schema()
    args.key = canonical([args.tenant, args.provider, args.operation_id])
    if args.action == "propose":
        return propose(args)
    with transaction(COORD, read=True) as db:
        row = lookup(db, args.key)
        if not row:
            raise ValueError("unknown identity")
        if args.action == "inspect":
            events = db.execute("SELECT * FROM audit WHERE id=? ORDER BY seq", (args.key,))
            return dict(row, audit=list(map(dict, events)))

    if args.action in ("replay", "reconcile") and row["state"] in PENDING:
        evidence = destination(args, row)
        if args.action == "reconcile" or evidence == "intact":
            return settle(args, row, evidence)

    with transaction(COORD) as db:
        state = row["state"]
        if args.action == "reconcile":
            return record(db, args, "not_pending")
        if args.digest != row["digest"]:
            return record(db, args, "digest_mismatch")
        if args.version != row["state_version"]:
            return record(db, args, "stale_version")
        if args.action == "replay" and state in PENDING:
            record(db, args, evidence, "uncertain" if state == "dispatching" else None)
            if state == "dispatching":
                return record(db, args, "fresh_version_required")
            if evidence != "absent":
                return record(db, args, "unsafe_replay")
        if args.action == "approve" and state == "proposed":
            return record(db, args, "approved", "approved")
        if args.action == "cancel" and state in ("proposed", "approved") and not row["attempts"]:
            return record(db, args, "cancelled", "cancelled")
        if (args.action, state) not in {("replay", "uncertain"), ("dispatch", "approved")}:
            return record(db, args, "invalid_state")
        if row["attempts"] >= LIMIT:
            return record(db, args, "budget_exhausted")
        crash("before_dispatch")
        row = record(db, args, "reserved", "dispatching")
    crash("after_reservation")
    outcome = destination(args, row, write=True)
    if outcome == "written":
        crash("after_commit")
    result = settle(args, row, outcome)
    crash("after_ack")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--destination", type=Path, default=Path("destination.db"))
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init")
    for action in ("propose", "inspect", "approve", "dispatch", "reconcile", "replay", "cancel"):
        command = commands.add_parser(action, allow_abbrev=False)
        for name in ("tenant", "provider", "operation_id"):
            command.add_argument(name, type=label)
        if action == "propose":
            command.add_argument("schema", choices=["v1"])
            command.add_argument("label", type=label)
        elif action in DECISIONS:
            command.add_argument("version", type=int)
            command.add_argument("digest")
            command.add_argument("--decision-id", required=True, type=label)
    args = parser.parse_args()
    try:
        args.destination = args.destination.resolve()
        result = execute(args)
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.error(str(error))
    print(canonical(result))
    if result.get("reason") in {
        "identity_conflict",
        "stale_version",
        "digest_mismatch",
        "invalid_state",
        "unsafe_replay",
        "fresh_version_required",
        "budget_exhausted",
        "not_pending",
    }:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
