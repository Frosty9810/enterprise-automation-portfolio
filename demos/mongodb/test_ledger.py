"""Acceptance tests against an actual local MongoDB server."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from ledger import EventConflict, Ledger, local_client

EVENT = {
    "tenant_id": "tenant-a",
    "event_id": "payment-1",
    "kind": "invoice_paid",
    "currency": "USD",
    "amount_minor": 1250,
}


class LedgerAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with local_client() as client:
            print(f"MongoDB server version: {client.server_info()['version']}", flush=True)

    def setUp(self):
        self.client = local_client()
        self.addCleanup(self.client.close)
        self.database = f"mongodb_ledger_test_{uuid4().hex}"
        self.addCleanup(self.client.drop_database, self.database)
        self.ledger = Ledger(self.client[self.database])

    def test_first_delivery(self):
        event = dict(EVENT)
        self.assertEqual(self.ledger.ingest(event), "inserted")
        self.assertEqual(event, EVENT)
        self.assertEqual(self.ledger.events.find_one({}, {"_id": 0}), EVENT)

    def test_exact_replay(self):
        self.ledger.ingest(EVENT)
        before = self.ledger.events.find_one()
        reordered = dict(reversed(list(EVENT.items())))
        self.assertEqual(self.ledger.ingest(reordered), "replayed")
        self.assertEqual(list(self.ledger.events.find()), [before])

    def test_conflicting_payload(self):
        self.ledger.ingest(EVENT)
        before = self.ledger.events.find_one()
        for change in ({"amount_minor": 2500}, {"currency": "EUR"}, {"kind": "invoice_issued"}):
            with self.subTest(change=change), self.assertRaises(EventConflict):
                self.ledger.ingest(EVENT | change)
        self.assertEqual(list(self.ledger.events.find()), [before])

    def test_tenant_isolation(self):
        self.assertEqual(self.ledger.ingest(EVENT), "inserted")
        other = EVENT | {"tenant_id": "tenant-b", "amount_minor": 5000}
        self.assertEqual(self.ledger.ingest(other), "inserted")
        self.assertEqual(self.ledger.ingest(other), "replayed")
        self.assertEqual(self.ledger.events.count_documents({"event_id": EVENT["event_id"]}), 2)
        self.assertEqual(self.ledger.summary("tenant-a")[0]["total_minor"].to_decimal(), 1250)
        self.assertEqual(self.ledger.summary("tenant-b")[0]["total_minor"].to_decimal(), 5000)
        self.assertEqual(self.ledger.summary("tenant-c"), [])

    def test_concurrent_duplicate_delivery(self):
        workers = 8
        barrier = Barrier(workers, timeout=10)

        def deliver(_):
            with local_client() as client:
                ledger = Ledger(client[self.database])
                barrier.wait()
                return ledger.ingest(EVENT)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(deliver, range(workers)))
        self.assertCountEqual(results, ["inserted", *(["replayed"] * (workers - 1))])
        self.assertEqual(list(self.ledger.events.find({}, {"_id": 0})), [EVENT])

    def test_invalid_input_without_mutation(self):
        self.ledger.ingest(EVENT)
        before = list(self.ledger.events.find())
        new = EVENT | {"event_id": "invalid-event"}
        invalid_events = [
            None,
            {},
            new | {"unexpected": True},
            new | {"tenant_id": "tenant a"},
            new | {"event_id": ""},
            new | {"kind": []},
            new | {"kind": "refund"},
            new | {"currency": "usd"},
            new | {"amount_minor": True},
            new | {"amount_minor": 1.5},
            new | {"amount_minor": 0},
            new | {"amount_minor": 1_000_000_001},
            EVENT | {"amount_minor": -1},
        ]
        for event in invalid_events:
            with self.subTest(event=event):
                with self.assertRaises(ValueError) as error:
                    self.ledger.ingest(event)
                self.assertNotIsInstance(error.exception, EventConflict)
                self.assertEqual(list(self.ledger.events.find()), before)

    def test_persisted_state_after_reconnect(self):
        with local_client() as original:
            Ledger(original[self.database]).ingest(EVENT)
        with local_client() as fresh:
            ledger = Ledger(fresh[self.database])
            self.assertEqual(list(ledger.events.find({}, {"_id": 0})), [EVENT])
            self.assertEqual(ledger.ingest(EVENT), "replayed")
            with self.assertRaises(EventConflict):
                ledger.ingest(EVENT | {"amount_minor": 1})

    def test_aggregation_separates_currency_and_kind(self):
        events = [
            EVENT,
            EVENT | {"event_id": "payment-2", "amount_minor": 500},
            EVENT | {"event_id": "payment-3", "currency": "EUR"},
            EVENT | {"event_id": "issue-1", "kind": "invoice_issued"},
        ]
        for event in events:
            self.ledger.ingest(event)
        self.ledger.ingest(EVENT)
        rows = [
            (r["currency"], r["kind"], r["count"], r["total_minor"].to_decimal())
            for r in self.ledger.summary("tenant-a")
        ]
        self.assertEqual(
            rows,
            [
                ("EUR", "invoice_paid", 1, Decimal(1250)),
                ("USD", "invoice_issued", 1, Decimal(1250)),
                ("USD", "invoice_paid", 2, Decimal(1750)),
            ],
        )


if __name__ == "__main__":
    unittest.main()
