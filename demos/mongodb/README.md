<!-- coderabbit-ai-generated:v1 -->

# MongoDB billing event ledger

A local Python and PyMongo demo for synthetic invoice events. From the repository root, with Docker and Python 3.14:

```sh
docker run --rm -d --name portfolio-mongodb -p 127.0.0.1:27017:27017 mongo:8.0.20
```

Wait for MongoDB to start. This command succeeds once the server is ready:

```sh
docker exec portfolio-mongodb mongosh --quiet --eval 'db.adminCommand({ping: 1})'
```

```sh
python3.14 -m venv demos/mongodb/.venv
demos/mongodb/.venv/bin/python -m pip install -r demos/mongodb/requirements.txt
demos/mongodb/.venv/bin/python demos/mongodb/ledger.py
demos/mongodb/.venv/bin/python -m unittest discover -s demos/mongodb -p test_ledger.py -v
docker stop portfolio-mongodb
```

The sample prints `inserted` on the first delivery into a fresh database, `replayed` on the second, and one USD payment totaling 1,250 minor units. Use the `unittest` line as the automated acceptance command. It prints the actual MongoDB version and exits nonzero on test or connection failures. The GitHub Actions workflow runs the same command against a MongoDB service container.

## Event contract

- Each event has exactly five fields: `tenant_id` and `event_id` (1–64 ASCII letters, digits, underscores or hyphens); `kind` (`invoice_issued` or `invoice_paid`); `currency` (three uppercase ASCII letters); and `amount_minor` (a positive integer up to 1,000,000,000).
- The database enforces a unique index on `(tenant_id, event_id)`. One journaled insert wins even when multiple clients deliver an event together. If the identity already exists, a payload with the same values returns `replayed` regardless of key order. Changed values raise `EventConflict`. Invalid input raises `ValueError` before the insert. Replays and conflicts leave the stored document unchanged.
- The summary groups one tenant's accepted events by currency and kind. MongoDB returns event counts and decimal sums in minor units. Keeping kinds separate avoids adding issued and paid totals together; the summary does not calculate open balances.

## Boundaries

The demo connects only to loopback. Set `MONGODB_PORT` if your local server uses another port. The CLI stores events in `mongodb_ledger_demo`; the tests create and drop their own randomly named databases. Stopping the disposable container removes its data. The reconnect test verifies state while MongoDB is still running.

Events are append only through the ledger API. Validation and tenant selection are application rules, not database authorization. The demo does not implement authentication, currency registry checks, invoice lifecycle reconciliation, network failure recovery, or production operations. It uses synthetic events and requires no Atlas credentials, live provider calls, or paid resources.
