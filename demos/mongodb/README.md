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

## Treasury agency directory

An operator rebuilding the directory needs to answer two questions. Which agencies are missing after a partial load, and does every stored document still match the published reference? The read model holds the top-tier code, name and abbreviation for five actual agencies selected from 111 USAspending entries retrieved on December 28, 2026. The stored snapshot is a projection of that response. Its manifest records both digests. Credit goes to the U.S. Department of the Treasury, Bureau of the Fiscal Service, USAspending.gov. [Source files and reuse information](../agency-onboarding/data/SOURCE.json)

With the loopback MongoDB container running and the virtual environment above installed, run these commands from the repository root before stopping the container. Each invocation opens a new client.

```sh
demos/mongodb/.venv/bin/python demos/mongodb/treasury_directory.py apply
demos/mongodb/.venv/bin/python demos/mongodb/treasury_directory.py reconcile
demos/mongodb/.venv/bin/python demos/mongodb/treasury_directory.py apply
demos/mongodb/.venv/bin/python -m unittest discover -s demos/mongodb -p test_treasury_directory.py -v
```

The first apply on an empty database inserts five documents. Reconciliation reads the dedicated collection and compares every key and field against the verified local projection. It reports missing, changed and unexpected identities and exits nonzero on drift. The second apply reports five already present and zero inserted.

The loader pins the projected bytes and uses their digest plus the three-character agency code as MongoDB's document identity. The leading zero in `012` is meaningful. Each insert uses journal acknowledgement. If a client stops after two writes, rerunning `apply` verifies the existing documents and fills the remaining three. On a reported conflict, inspect the source manifest and stored document first. To rebuild separately, pass `--database treasury_directory_rebuild` to both commands and reconcile that database before using it.

| Behavior | Acceptance case |
| --- | --- |
| Fresh processes read the same five stored documents and replay creates zero | `test_empty_first_apply_restart_and_exact_replay` |
| A database validator interrupts the third insert, then a new client recovers the three missing agencies | `test_interrupted_batch_resumes_only_missing_documents` |
| Altering a source row fails with either its old digest or a replacement manifest digest | `test_changed_bytes_with_claimed_or_replaced_digest_leave_database_empty` |
| Missing, changed and unexpected stored identities are reported, with conflicting data retained for inspection | `test_reconciliation_identifies_and_preserves_conflicts` |
| Unexpected numeric and string IDs remain distinguishable in the JSON report | `test_unexpected_integer_and_string_ids_remain_distinguishable` |
| Three concurrent loader processes converge on five inserts in total | `test_simultaneous_loaders_converge` |

The acceptance cases use a local MongoDB server, the two committed source files and separate temporary databases. The process-restart test keeps the server running. The trusted operator owns this single-snapshot collection. Reconciliation reads it with a cursor. Run it while manual edits and deletions are paused to obtain a stable report. Each applied document commits separately. The data describe public agency identities. No bookings, payments or Treasury account activity are inferred.
