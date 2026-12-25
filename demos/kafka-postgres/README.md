<!-- coderabbit-ai-generated:v1 -->

# Kafka → PostgreSQL payment recovery

Run from the repository root as an unprivileged Linux user with Bash, curl, tar,
sha512sum, timeout, Java 21, PostgreSQL 18 server binaries and uv (Python 3.12+).

```sh
bash demos/kafka-postgres/accept.sh
```

Set `PG_BIN` if the binaries are outside `/usr/lib/postgresql/18/bin`.
The runner downloads Apache Kafka 3.9.1 and verifies its SHA-512 digest.
For repeat runs, set `KAFKA_ARCHIVE` to the absolute path of a cached
`kafka_2.13-3.9.1.tgz`. uv resolves the pinned clients in recovery.py.
Reserve loopback ports 19092 and 19093. PostgreSQL uses a Unix socket in a
private temporary directory with TCP disabled. The exit trap stops both
processes and removes the temporary cluster, logs and broker files on success,
failure or interruption. No existing database or topic is needed.

## What to look for

The producer sends six synthetic records to one partition. A single worker
reads the group's next offset, then processes each record in a SQL transaction.
Only a new payment ID increments the balance. Matching ID and cents are a
no-op. A different amount for the same ID preserves the original and records
a conflict. Invalid JSON and an invalid amount go to the same quarantine
table, keyed by topic, partition and offset with the original bytes.

The runner deliberately terminates worker processes and checks durable state:

| Exit point | PostgreSQL | Kafka next offset |
| --- | --- | --- |
| After insert, before balance update | Empty ledger, zero balance | Unset |
| After SQL commit, before offset commit | a = 125 cents | Unset |
| After recording the conflict | One conflict, a still counted once | 2 |
| Restart, then explicit replay from zero | a + b = 200 cents, one conflict and two invalid records | 6 after each pass |

Expect 14 PASS lines and exit status zero. A failed check stops the run.
Delivery is at least once: synchronous offset commits follow durable SQL
writes, so a crash can repeat a delivery. The database keys protect the
effects. The replay deliberately rewinds this disposable group's progress;
the demo assumes exclusive partition ownership and a single broker.
