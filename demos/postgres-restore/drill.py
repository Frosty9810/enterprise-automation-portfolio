"""Measure a PostgreSQL 17 logical restore using fresh source and destination clusters."""

import csv
import hashlib
import io
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

from fetch_snapshot import COLUMNS, DATA, verify_csv

SCHEMA = """
CREATE TABLE public.earthquakes (
    event_id TEXT COLLATE "C" PRIMARY KEY,
    occurred_ms BIGINT NOT NULL,
    updated_ms BIGINT NOT NULL,
    source_network TEXT NOT NULL,
    magnitude_milli INTEGER
)
"""
EXPORT = """
COPY (SELECT event_id, occurred_ms, updated_ms, source_network, magnitude_milli
      FROM public.earthquakes ORDER BY event_id COLLATE "C")
TO STDOUT WITH (FORMAT CSV, HEADER)
"""


class CommandFailure(RuntimeError):
    """A PostgreSQL command returned a failure status."""


def is_postgres_17(version_output: str) -> bool:
    return re.match(r"postgres \(PostgreSQL\) 17\.[0-9]+\b", version_output.strip()) is not None


def run_tool(name, *args, env, data=None):
    exe = Path(os.environ["PGBIN"]) / name if os.environ.get("PGBIN") else name
    command = [str(exe), *map(str, args)]
    if os.name == "nt" and name == "pg_ctl" and args[-1] == "start":
        # The Windows launcher leaves its CMD child alive for the lifetime of postgres.
        # Capturing with a pipe would wait for that child to release its inherited handles.
        with tempfile.TemporaryFile() as log:
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=120,
            )
            log.seek(0)
            diagnostic = log.read() if result.returncode else b""
    else:
        result = subprocess.run(command, input=data, capture_output=True, env=env, timeout=120)
        diagnostic = result.stderr
    if result.returncode:
        detail = diagnostic.decode("utf-8", errors="replace").strip()
        raise CommandFailure(f"{name} exited {result.returncode}: {detail}")
    return result.stdout or b""


@contextmanager
def workspace():
    parent = os.environ.get("RUNNER_TEMP") if os.name == "nt" else None
    directory = Path(tempfile.mkdtemp(prefix="portfolio-pg-restore-", dir=parent))
    try:
        if os.name == "nt":
            # initdb drops the Administrators SID. Give its user a direct, inheritable grant.
            identity = subprocess.run(
                ["whoami.exe", "/user", "/fo", "csv", "/nh"],
                check=True,
                capture_output=True,
                timeout=15,
            )
            [(_name, sid)] = csv.reader(identity.stdout.decode(errors="replace").splitlines())
            if not re.fullmatch(r"S-1-\d+(?:-\d+)+", sid):
                raise RuntimeError("could not resolve the current Windows user SID")
            subprocess.run(
                [
                    "icacls.exe",
                    str(directory),
                    "/inheritance:r",
                    "/grant:r",
                    f"*{sid}:(OI)(CI)M",
                    "*S-1-5-18:(OI)(CI)F",
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
        yield directory
    finally:
        if any(directory.glob("*/pgdata/postmaster.pid")):
            print(f"Cluster shutdown unconfirmed; retained {directory}", file=sys.stderr)
        else:
            shutil.rmtree(directory)


class Cluster:
    def __init__(self, directory):
        self.directory = directory
        self.pgdata = directory / "pgdata"
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PG")}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.env.update(
            PGHOST="127.0.0.1",
            PGPORT=str(port),
            PGUSER="drill",
            PGDATABASE="postgres",
            PGPASSWORD=secrets.token_urlsafe(32),
            PGCONNECT_TIMEOUT="5",
            PGCLIENTENCODING="UTF8",
            LC_ALL="C",
        )

    def command(self, name, *args, data=None):
        return run_tool(name, *args, env=self.env, data=data)

    def sql(self, query, *, data=None):
        return self.command(
            "psql",
            "-X",
            "--no-password",
            "--quiet",
            "--tuples-only",
            "--no-align",
            "--set=ON_ERROR_STOP=1",
            "--command",
            query,
            data=data,
        )

    @contextmanager
    def running(self):
        self.directory.mkdir()
        if not is_postgres_17(self.command("postgres", "--version").decode()):
            raise ValueError("the drill requires PostgreSQL 17 binaries")
        password_file = self.directory / "initial-password"
        password_file.write_text(self.env["PGPASSWORD"] + "\n", encoding="utf-8")
        try:
            self.command(
                "initdb",
                "-D",
                self.pgdata,
                "-U",
                "drill",
                "-E",
                "UTF8",
                "--locale=C",
                "--auth=scram-sha-256",
                "--pwfile",
                password_file,
            )
        finally:
            password_file.unlink()
        with (self.pgdata / "postgresql.conf").open("a", encoding="utf-8") as config:
            config.write("\nlisten_addresses = '127.0.0.1'\nunix_socket_directories = ''\n")
            config.write(f"port = {self.env['PGPORT']}\n")
        try:
            self.command(
                "pg_ctl", "-D", self.pgdata, "-l", self.directory / "server.log", "-w", "start"
            )
            actual = Path(self.sql("SHOW data_directory").decode().strip())
            if not self.pgdata.samefile(actual):
                raise ValueError("server data directory differs from the new cluster")
            yield self
        finally:
            if (self.pgdata / "postmaster.pid").exists():
                self.command("pg_ctl", "-D", self.pgdata, "-m", "fast", "-w", "stop")


def source_snapshot():
    data = (DATA / "events.csv").read_bytes()
    expected = json.loads((DATA / "EXPECTED.json").read_bytes())
    return data, verify_csv(data, expected)


def backup(server, data, archive):
    server.sql(SCHEMA)
    server.sql("COPY public.earthquakes FROM STDIN WITH (FORMAT CSV, HEADER MATCH)", data=data)
    start = perf_counter()
    server.command("pg_dump", "--format=custom", "--no-owner", "--no-acl", "--file", archive)
    elapsed = perf_counter() - start
    return hashlib.sha256(archive.read_bytes()).hexdigest(), elapsed


def user_relations(server):
    return int(
        server.sql("""
        SELECT count(*) FROM pg_class c JOIN pg_namespace n ON c.relnamespace = n.oid
        WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema'
    """)
    )


def restore(server, archive, digest):
    initial_relations = user_relations(server)
    if initial_relations:
        raise ValueError("destination must have zero user relations")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("archive digest mismatch")
    start = perf_counter()
    server.command(
        "pg_restore",
        "--dbname=postgres",
        "--exit-on-error",
        "--single-transaction",
        "--no-owner",
        "--no-acl",
        archive,
    )
    return {
        "restore_seconds": round(perf_counter() - start, 6),
        "initial_destination_user_relations": initial_relations,
    }


def reconcile(server, data):
    contract = (
        server.sql("""
        SELECT a.attname || ':' || format_type(a.atttypid, a.atttypmod) || ':' || a.attnotnull
        FROM pg_attribute a
        WHERE a.attrelid = 'public.earthquakes'::regclass AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY a.attnum
    """)
        .decode()
        .splitlines()
    )
    if contract != [
        "event_id:text:true",
        "occurred_ms:bigint:true",
        "updated_ms:bigint:true",
        "source_network:text:true",
        "magnitude_milli:integer:false",
    ]:
        raise ValueError("restored columns, types or nullability differ from the schema")
    pk = (
        server.sql("""
        SELECT pg_get_constraintdef(oid) FROM pg_constraint
        WHERE conrelid = 'public.earthquakes'::regclass AND contype = 'p'
    """)
        .decode()
        .strip()
    )
    if pk != "PRIMARY KEY (event_id)":
        raise ValueError("restored primary key differs from the expected event identity")
    # COPY TO STDOUT normally uses LF. Native psql on Windows may translate stdout to CRLF.
    actual = server.sql(EXPORT).replace(b"\r\n", b"\n")
    if actual != data:
        original = list(csv.reader(io.StringIO(data.decode("utf-8"))))
        recovered = list(csv.reader(io.StringIO(actual.decode("utf-8"))))
        if len(recovered) != len(original):
            raise ValueError(
                f"row count mismatch: expected {len(original) - 1}, got {len(recovered) - 1}"
            )
        for expected_row, recovered_row in zip(original[1:], recovered[1:], strict=True):
            if expected_row != recovered_row:
                fields = [
                    c
                    for c, a, b in zip(COLUMNS, expected_row, recovered_row, strict=True)
                    if a != b
                ]
                raise ValueError(f"source mismatch at {expected_row[0]}: {', '.join(fields)}")
        raise ValueError("export header or canonical encoding mismatch")
    return {
        "rows": actual.count(b"\n") - 1,
        "csv_sha256": hashlib.sha256(actual).hexdigest(),
        "primary_key": pk,
    }


def drill():
    data, expected = source_snapshot()
    with workspace() as work:
        archive = work / "events.dump"
        with Cluster(work / "source").running() as source:
            digest, dump_seconds = backup(source, data, archive)
            source_bytes = int(source.sql("SELECT pg_database_size(current_database())"))
        # Exiting the source context above waits for shutdown before initializing the destination.
        stopped = not (source.pgdata / "postmaster.pid").exists()
        if not stopped:
            raise RuntimeError("source shutdown unconfirmed")
        outage_start = perf_counter()
        with Cluster(work / "destination").running() as dest:
            restore_receipt = restore(dest, archive, digest)
            start = perf_counter()
            restored = reconcile(dest, data)
            verified_at = perf_counter()
            server_version = dest.sql("SELECT version()").decode().strip()
            return {
                "source": expected,
                "restored": restored,
                "source_database_bytes": source_bytes,
                "archive_bytes": archive.stat().st_size,
                "archive_sha256": digest,
                "source_stopped_before_restore": stopped,
                **restore_receipt,
                "dump_seconds": round(dump_seconds, 6),
                "verification_seconds": round(verified_at - start, 6),
                "source_stopped_to_verified_seconds": round(verified_at - outage_start, 6),
                "environment": {
                    "os": platform.platform(),
                    "python": platform.python_version(),
                    "postgres": server_version,
                    "pg_restore": dest.command("pg_restore", "--version").decode().strip(),
                    "pg_dump": dest.command("pg_dump", "--version").decode().strip(),
                },
            }


if __name__ == "__main__":
    print(json.dumps(drill(), indent=2))
