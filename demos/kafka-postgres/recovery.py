# /// script
# requires-python = ">=3.12"
# dependencies = ["confluent-kafka==2.13.2", "psycopg[binary]==3.3.3"]
# ///
"""Synthetic payments, one topic partition and one manually assigned consumer."""

import json
import os
import subprocess
import sys
from contextlib import closing

import psycopg
from confluent_kafka import OFFSET_INVALID, Consumer, Producer, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic

BROKER = {"bootstrap.servers": "127.0.0.1:19092"}
TOPIC = "payments"
FIRST = b'{"id":"a","cents":125}'
EVENTS = [
    FIRST,
    b'{"cents":125, "id":"a"}',
    b'{"id":"a","cents":999}',
    b"{broken",
    b'{"id":"x","cents":true}',
    b'{"id":"b","cents":75}',
]


def connect():
    return psycopg.connect(host=sys.argv[1], dbname="postgres", user="demo", autocommit=True)


def parse(raw):
    try:
        event = json.loads(raw or b"")
    except (ValueError, RecursionError):
        return None
    if not isinstance(event, dict) or event.keys() != {"id", "cents"}:
        return None
    key, cents = event["id"], event["cents"]
    if not isinstance(key, str) or not key.isascii() or not key.isalnum() or len(key) > 64:
        return None
    if type(cents) is not int or not 0 < cents <= 2147483647:
        return None
    return key, cents


def apply(db, message, crash):
    raw = message.value()
    event = parse(raw)
    if event:
        inserted = db.execute(
            "INSERT INTO payments VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING cents", event
        ).fetchone()
        if inserted:
            if crash == "inside":
                os._exit(41)
            db.execute("UPDATE balance SET cents = cents + %s", inserted)
            return
        if db.execute("SELECT 1 FROM payments WHERE id=%s AND cents=%s", event).fetchone():
            return
    db.execute(
        "INSERT INTO quarantine VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
        (
            message.topic(),
            message.partition(),
            message.offset(),
            raw,
            "conflict" if event else "invalid",
        ),
    )


def consumer():
    return Consumer(
        {
            **BROKER,
            "group.id": "ledger",
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
        }
    )


def consume(mode):
    with connect() as db, closing(consumer()) as client:
        start = checkpoint(client)
        if mode == "replay" or start == OFFSET_INVALID:
            start = 0
        client.assign([TopicPartition(TOPIC, 0, start)])
        for offset in range(start, len(EVENTS)):
            message = client.poll(15)
            if message is None or message.error() or message.offset() != offset:
                raise RuntimeError(f"Expected offset {offset}, got {message}")
            with db.transaction():
                apply(db, message, mode)
            if mode == "after":
                os._exit(42)
            if mode == "quarantined" and offset == 2:
                os._exit(43)
            result = client.commit(message=message, asynchronous=False)
            if result[0].error:
                raise RuntimeError(result[0].error)
            print(f"{mode}: applied {offset}, committed {offset + 1}")


def run_worker(mode, expected=0):
    result = subprocess.run([sys.executable, __file__, sys.argv[1], mode], check=False)
    if result.returncode != expected:
        raise RuntimeError(f"{mode}: unexpected exit {result.returncode}")


def check(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: {actual!r} != {expected!r}")
    print("PASS", label, flush=True)


def checkpoint(client):
    part = client.committed([TopicPartition(TOPIC, 0)], timeout=10)[0]
    if part.error:
        raise RuntimeError(part.error)
    return part.offset


def acceptance(db, observer):
    db.execute("""
        CREATE TABLE payments(id text PRIMARY KEY, cents integer NOT NULL);
        CREATE TABLE balance(cents bigint NOT NULL);
        INSERT INTO balance VALUES (0);
        CREATE TABLE quarantine(
            topic text, partition_id integer, position bigint, raw bytea, reason text,
            PRIMARY KEY(topic, partition_id, position)
        )
    """)
    admin = AdminClient(BROKER)
    admin.create_topics([NewTopic(TOPIC, 1, 1)])[TOPIC].result(timeout=15)
    producer = Producer({**BROKER, "enable.idempotence": True})
    for raw in EVENTS:
        producer.produce(TOPIC, raw, partition=0)
    check("producer drained", producer.flush(15), 0)
    with closing(consumer()) as client:
        check(
            "broker log",
            client.get_watermark_offsets(TopicPartition(TOPIC, 0), timeout=10),
            (0, len(EVENTS)),
        )

    def ledger():
        return (
            db.execute("SELECT * FROM payments ORDER BY id").fetchall(),
            db.execute("SELECT cents FROM balance").fetchall(),
        )

    run_worker("inside", 41)
    check("partial transaction rolled back", ledger(), ([], [(0,)]))
    check("no offset after rollback", checkpoint(observer), OFFSET_INVALID)
    run_worker("after", 42)
    check("durable before acknowledgment", ledger(), ([("a", 125)], [(125,)]))
    check("first delivery still pending", checkpoint(observer), OFFSET_INVALID)
    run_worker("quarantined", 43)
    check(
        "conflict stored before acknowledgment",
        db.execute("SELECT position,reason FROM quarantine").fetchall(),
        [(2, "conflict")],
    )
    check("restart must resume at conflict", checkpoint(observer), 2)
    for mode in ("restart", "replay"):
        run_worker(mode)
        check(f"{mode}: unique payments and balance", ledger(), ([("a", 125), ("b", 75)], [(200,)]))
        check(
            f"{mode}: quarantine",
            db.execute("SELECT position, raw, reason FROM quarantine ORDER BY position").fetchall(),
            [(2, EVENTS[2], "conflict"), (3, EVENTS[3], "invalid"), (4, EVENTS[4], "invalid")],
        )
        check(f"{mode}: next offset", checkpoint(observer), len(EVENTS))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        consume(sys.argv[2])
    else:
        with connect() as db, closing(consumer()) as observer:
            acceptance(db, observer)
