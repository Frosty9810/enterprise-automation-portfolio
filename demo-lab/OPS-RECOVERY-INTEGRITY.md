# OPS-01 recovery receipt integrity

Run the local fault drill with Node.js 24:

~~~sh
node demo-lab/run-ops-receipt-integrity.mjs
node --test demo-lab/ops-receipt-integrity.test.mjs
~~~

A timeout before a write and a timeout after a write need different recovery actions. The first can be retried within the attempt cap. The second requires reconciliation against the persisted effect. The drill drives the original SQLite desk through both paths and reads the resulting receipts without changing them.

Read the state and integrity findings together. An uncertain receipt can be internally consistent when it has one matching local effect and an acknowledgement-loss event. An uncertain receipt whose effect row has disappeared needs investigation. A stopped receipt should have exhausted its attempt allowance without creating an effect.

The CLI prints the receipt IDs, statuses and named findings. The synthetic payload remains in the temporary database.

## Inspect a saved workshop receipt

The fault drill above creates its own disposable fixtures. To inspect one receipt already saved by your local workshop, supply its existing database file and receipt ID explicitly:

~~~sh
node demo-lab/inspect-ops-receipt.mjs --database "path/to/lab.sqlite" --receipt <64-lowercase-hex-receipt-id>
node --test demo-lab/inspect-ops-receipt.test.mjs
~~~

Use the SQLite file configured for that workshop; the command does not search for databases. It opens a read-only connection and uses one read snapshot. It does not initialize missing tables, create a missing database, acknowledge review, execute, retry or reconcile. Inspect only a lab-created database you intend to read. SQLite may use journal/WAL sidecar files; this command is not a sandbox for arbitrary database files.

The JSON contains the receipt ID, lifecycle status, inferred attempt/event counts, effect comparison and named findings. It omits the database path, contact payload, event details and reviewer label. Errors omit raw driver diagnostics. Exit codes distinguish **0** (internally consistent), **1** (an inspected receipt has integrity findings) and **2** (invalid arguments or an unreadable/unrecognized database or receipt). `--help` prints usage without opening a database. Unknown, duplicate and action flags are rejected.

An internally consistent **uncertain** receipt exits 0 because its history and matching effect agree; it is still uncertain. Inspection performs no reconciliation and grants no authority to repeat a write. Return to the original workshop interface and inspect its recovery controls separately. A green report also does not establish current source freshness or external delivery.

The drill uses synthetic contacts and a disposable local database. Its verifier checks one receipt and its persisted history and effect. It can detect the tested inconsistencies between those rows. Identity is checked against the saved source hash. The verifier does not compare that hash with a live checkout or prove that the local history is complete. It does not authenticate operators, establish provider delivery or detect a party that can coherently rewrite the entire record.
