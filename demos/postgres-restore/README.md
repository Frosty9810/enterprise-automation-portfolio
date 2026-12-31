# Rehearse a PostgreSQL restore with a frozen earthquake catalog

An operator has a backup and a reporting deadline. How long does it take to start a fresh server, restore the database and show that every published observation survived? This drill loads **13,252 USGS earthquake records** into PostgreSQL 17, takes a custom-format logical backup, shuts down the source, and restores into a separately initialized destination cluster. The input is a five-field projection of the USGS `us` catalog for January through June 2025. The comparison uses the exact revisions returned on the recorded retrieval date. [Source manifest](data/SOURCE.json) · [Expected counts and digest](data/EXPECTED.json)

## Run it

Use Python 3.11 or newer and the PostgreSQL 17 server and client binaries from the same installation. Run as an ordinary user with writable temporary storage. From the repository root:

```sh
cd demos/postgres-restore
# Set PGBIN if the PostgreSQL 17 binaries are outside PATH.
export PGBIN=/usr/lib/postgresql/17/bin
python fetch_snapshot.py
python drill.py
python -m unittest -v test_drill
```

In PowerShell, set `$env:PGBIN` to your installation's `bin` directory. The two clusters use random loopback ports and independent, generated local passwords. The drill has no database URL argument. Each initialization targets its own newly created data directory, and SQL operations begin only after the connected server reports that directory. The normal run reads the committed CSV offline. To compare a newly requested response with the frozen projection, run `python fetch_snapshot.py --refetch`. USGS can revise historical records. Credit to the U.S. Geological Survey.

## Interpret the JSON receipt

On Windows, the drill grants the invoking account access to its new scratch directory by SID so `initdb` can use its restricted process token. Hosted Windows runs place this directory under `RUNNER_TEMP`.

| Measurement | Starts | Ends |
| --- | --- | --- |
| `dump_seconds` | Immediately before `pg_dump --format=custom` | The dump tool exits successfully |
| `restore_seconds` | Immediately before `pg_restore --single-transaction` | The restore tool exits successfully |
| `verification_seconds` | Immediately before restored schema and data inspection | The sorted export matches the original CSV |
| `source_stopped_to_verified_seconds` | After the source has shut down | The new destination has started, passed its empty-relation and archive checks, completed restore, and returned matching data |

The receipt records the server, dump and restore versions, OS, Python version, archive size and digest, database footprint (including catalogs), row counts and canonical CSV digest. Times are monotonic wall-clock measurements for this run. Hardware, filesystem caches and host load affect them. The interruption interval assumes that a valid archive and the committed source reference are already locally available. Operator response, off-site transfer, point-in-time recovery, cluster roles and application failover are outside the exercise.

## Check the restored state

Before starting PostgreSQL, the source verifier checks the CSV byte count, row count and digest, then groups its timestamps by UTC month in an in-memory SQLite database. One regression moves an expected observation from January to February while preserving both the CSV and the six-month total. Another checks that the version guard accepts PostgreSQL 17 with a vendor suffix and rejects a different server major.

The loader maps UTC epoch milliseconds to `BIGINT`, preserves the source network and stores magnitudes as exact thousandths. Reconciliation checks the five column names, order, PostgreSQL types, nullability and primary key on `event_id`. It exports every projected field in byte-sorted event-ID order and compares the complete CSV, including the header, to the source bytes (normalizing Windows stdout line endings). On a value discrepancy the verifier reports the observation and field. Counts alone cannot detect a changed revision timestamp.

| Fault in a disposable cluster | Expected result |
| --- | --- |
| Truncate the archive while retaining its original digest | The digest check refuses the archive and the destination stays empty. |
| Use the truncated file's own digest | PostgreSQL rejects the broken archive; the transaction leaves zero user relations. Retrying the intact archive passes full reconciliation. |
| Increment one stored revision by one millisecond | Row count stays constant; the verifier identifies the affected event and `updated_ms`. |
| Remove the restored primary key | Reconciliation fails even with unchanged row values. |
| Place a table in an existing destination schema named `pgx` | Restore refuses the destination and preserves the table and its contents. |

If an ordinary run fails, inspect the CLI error and repeat with a fresh pair of clusters. On normal exit the drill stops its servers and removes its temporary directory. If shutdown cannot be confirmed it keeps the temporary files and prints the path. Verify that the indicated cluster has stopped before removing its data. These are local, same-major-version recovery measurements for one source snapshot and one user table.
