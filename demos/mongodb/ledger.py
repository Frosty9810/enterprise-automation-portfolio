"""Local ledger for synthetic invoice events."""

import os
import re

from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from pymongo.write_concern import WriteConcern

IDENTITY = ("tenant_id", "event_id")
FIELDS = {*IDENTITY, "kind", "currency", "amount_minor"}
KINDS = {"invoice_issued", "invoice_paid"}


class EventConflict(ValueError):
    """This tenant and event ID already belong to a different payload."""


def local_client():
    return MongoClient(
        "127.0.0.1",
        port=int(os.environ.get("MONGODB_PORT", "27017")),
        directConnection=True,
        serverSelectionTimeoutMS=5000,
    )


def _validate_id(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value):
        raise ValueError(f"{field} must be a 1–64 character ASCII identifier")


def _validate(event):
    if not isinstance(event, dict) or event.keys() != FIELDS:
        raise ValueError(
            "event must contain exactly tenant_id, event_id, kind, currency, amount_minor"
        )
    for field in IDENTITY:
        _validate_id(event[field], field)
    if not isinstance(event["kind"], str) or event["kind"] not in KINDS:
        raise ValueError("kind must be invoice_issued or invoice_paid")
    if not isinstance(event["currency"], str) or not re.fullmatch(r"[A-Z]{3}", event["currency"]):
        raise ValueError("currency must be a three-letter uppercase code")
    if type(event["amount_minor"]) is not int or not 1 <= event["amount_minor"] <= 1_000_000_000:
        raise ValueError("amount_minor must be an integer in 1..1000000000")


class Ledger:
    def __init__(self, database):
        self.events = database.get_collection("events", write_concern=WriteConcern(w=1, j=True))
        self.events.create_index([(field, 1) for field in IDENTITY], unique=True)

    def ingest(self, event):
        """Return 'inserted' or 'replayed', or raise EventConflict."""
        _validate(event)
        identity = {field: event[field] for field in IDENTITY}
        try:
            self.events.insert_one(dict(event))
        except DuplicateKeyError as exc:
            # Only collisions on the ledger's identity index can be replays.
            if (exc.details or {}).get("keyPattern") != dict.fromkeys(IDENTITY, 1):
                raise
            stored = self.events.find_one(identity, {"_id": 0})
            if stored is None:
                raise
            if stored != event:
                raise EventConflict("event identity already has a different payload") from exc
            return "replayed"
        return "inserted"

    def summary(self, tenant_id):
        """Count events and sum minor units per currency and event kind for one tenant."""
        _validate_id(tenant_id, "tenant_id")
        return list(
            self.events.aggregate(
                [
                    {"$match": {"tenant_id": tenant_id}},
                    {
                        "$group": {
                            "_id": {"currency": "$currency", "kind": "$kind"},
                            "count": {"$sum": 1},
                            "total_minor": {"$sum": {"$toDecimal": "$amount_minor"}},
                        }
                    },
                    {
                        "$project": {
                            "_id": 0,
                            "currency": "$_id.currency",
                            "kind": "$_id.kind",
                            "count": 1,
                            "total_minor": 1,
                        }
                    },
                    {"$sort": {"currency": 1, "kind": 1}},
                ]
            )
        )


if __name__ == "__main__":
    from bson.json_util import dumps

    with local_client() as client:
        ledger = Ledger(client.mongodb_ledger_demo)
        event = {
            "tenant_id": "demo-tenant",
            "event_id": "invoice-001",
            "kind": "invoice_paid",
            "currency": "USD",
            "amount_minor": 1250,
        }
        print(ledger.ingest(event))
        print(ledger.ingest(event))
        print(dumps(ledger.summary("demo-tenant")))
