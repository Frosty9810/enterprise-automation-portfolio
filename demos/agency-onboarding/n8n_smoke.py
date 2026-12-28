"""Execute the native n8n handoff twice against a temporary loopback server."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4

import psycopg

HERE = Path(__file__).resolve().parent
STEPS = {"Queue local handoff": "/enqueue", "Save local CRM receipt": "/deliver"}


@contextmanager
def coordinator(directory):
    directory.mkdir()
    ready = directory / "ready.txt"
    with ready.open("wb") as stdout, (directory / "server.log").open("wb") as stderr:
        process = subprocess.Popen(
            [sys.executable, "-u", str(HERE / "server.py"), "--port", "0"],
            cwd=HERE,
            stdout=stdout,
            stderr=stderr,
        )
        try:
            deadline = time.monotonic() + 25
            while True:
                if process.poll() is not None:
                    raise RuntimeError(
                        f"loopback coordinator exited with code {process.returncode}"
                    )
                line, separator, _ = ready.read_text(encoding="utf-8").partition("\n")
                if separator:
                    port = json.loads(line)["port"]
                    if type(port) is not int or not 1 <= port <= 65535:
                        raise RuntimeError("loopback coordinator reported an invalid port")
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError("loopback coordinator readiness timed out")
                time.sleep(0.05)
            yield port
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


def request(port, path, body=None, *, accepted=(200,)):
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as connection:
        if body is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status not in accepted:
            raise RuntimeError(f"{path} returned unexpected HTTP status {response.status}")
        return json.load(response) if response.status == 200 else None


def render_workflow(port, booking_id):
    workflow = json.loads((HERE / "workflow.json").read_text(encoding="utf-8"))
    nodes = [node for node in workflow["nodes"] if node["type"] == "n8n-nodes-base.httpRequest"]
    if workflow["active"] is not False or [node["name"] for node in nodes] != list(STEPS):
        raise ValueError("expected the inactive, two-step loopback workflow template")
    for node in nodes:
        params = node["parameters"]
        path = STEPS[node["name"]]
        if params["method"] != "POST" or params["url"] != f"http://127.0.0.1:__PORT__{path}":
            raise ValueError(f"unexpected workflow destination for {node['name']}")
        params["url"] = f"http://127.0.0.1:{port}{path}"
        params["jsonBody"] = json.dumps({"booking_id": booking_id})
    return workflow


def execute_n8n(node, n8n, directory, port, booking_id):
    directory.mkdir()
    workflow = render_workflow(port, booking_id)
    path = directory / "workflow.json"
    path.write_text(json.dumps(workflow), encoding="utf-8")
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"}
    }
    env.update(
        N8N_USER_FOLDER=str(directory),
        N8N_DIAGNOSTICS_ENABLED="false",
        N8N_VERSION_NOTIFICATIONS_ENABLED="false",
        N8N_TEMPLATES_ENABLED="false",
        N8N_PERSONALIZATION_ENABLED="false",
        N8N_LOG_LEVEL="error",
        N8N_LISTEN_ADDRESS="127.0.0.1",
        N8N_RUNNERS_BROKER_LISTEN_ADDRESS="127.0.0.1",
    )

    def cli(*args):
        completed = subprocess.run(
            [node, str(n8n), *args],
            cwd=directory,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        if completed.returncode:
            raise RuntimeError(f"n8n {args[0]} exited {completed.returncode}: {completed.stdout}")
        return completed.stdout

    cli("import:workflow", f"--input={path}")
    raw = cli("execute", f"--id={workflow['id']}", "--rawOutput")
    for location in re.finditer(r"(?m)^\{", raw):
        try:
            execution, _ = json.JSONDecoder().raw_decode(raw[location.start() :])
        except json.JSONDecodeError:
            continue
        result = execution.get("data", {}).get("resultData") or execution.get("resultData")
        if result is not None:
            if result.get("error"):
                raise RuntimeError(f"n8n reported a workflow error: {result['error']}")
            outputs = {
                name: result["runData"][name][0]["data"]["main"][0][0]["json"] for name in STEPS
            }
            assert all(report["booking_id"] == booking_id for report in outputs.values())
            return outputs["Save local CRM receipt"]
    raise RuntimeError("n8n did not return a workflow execution receipt")


def ledger_counts(db_url, booking_id):
    with psycopg.connect(db_url, connect_timeout=5) as db:
        outbox = db.execute(
            "SELECT count(*) FROM handoff_outbox WHERE booking_id = %s", (booking_id,)
        ).fetchone()[0]
        receipts = db.execute(
            "SELECT count(*) FROM crm_receipts WHERE booking_id = %s", (booking_id,)
        ).fetchone()[0]
        return outbox, receipts


def smoke(node, n8n, db_url, directory):
    booking_id = f"lab-n8n-{uuid4().hex}"
    held_id = f"{booking_id}-held"
    fresh_runs = 0
    with coordinator(directory / "first-server") as port:
        request(port, "/cases", {"booking_id": held_id, "agency_code": "012"})
        request(port, "/review", {"booking_id": held_id, "decision": "hold"})
        request(port, "/enqueue", {"booking_id": held_id}, accepted=(409,))
        request(port, "/deliver", {"booking_id": held_id}, accepted=(409,))
        held = request(port, f"/cases/{held_id}")
        assert held["decision"] == "hold"
        assert not held["queued"] and not held["delivered"] and held["receipt"] is None
        held_outbox, held_receipts = ledger_counts(db_url, held_id)
        assert (held_outbox, held_receipts) == (0, 0)

        request(port, "/cases", {"booking_id": booking_id, "agency_code": "012"})
        request(port, "/review", {"booking_id": booking_id, "decision": "approve"})
        first_result = execute_n8n(node, n8n, directory / "first-profile", port, booking_id)
        fresh_runs += 1
        first = request(port, f"/cases/{booking_id}")
        source_sha256 = hashlib.sha256((HERE / "data" / "agencies.json").read_bytes()).hexdigest()
        assert first["agency_code"] == "012"
        assert first["agency_name"] == "Department of Agriculture"
        assert first["source_sha256"] == source_sha256
        assert first["queued"] and first["delivered"] and isinstance(first["receipt"], dict)
        assert first["receipt"]["agency_code"] == "012"
        assert first["receipt"]["source_sha256"] == source_sha256
        assert first_result["receipt"] == first["receipt"]
        assert ledger_counts(db_url, booking_id) == (1, 1)

    with coordinator(directory / "second-server") as port:
        assert request(port, f"/cases/{booking_id}") == first
        second_result = execute_n8n(node, n8n, directory / "second-profile", port, booking_id)
        fresh_runs += 1
        second = request(port, f"/cases/{booking_id}")
        assert second == first
        assert second_result["receipt"] == first["receipt"]
        outbox, receipts = ledger_counts(db_url, booking_id)
        assert (outbox, receipts) == (1, 1)

    return {
        "booking_id": booking_id,
        "source_sha256": first["source_sha256"],
        "n8n_executions": fresh_runs,
        "outbox_rows": outbox,
        "crm_receipts": receipts,
        "held_outbox_rows": held_outbox,
        "held_crm_receipts": held_receipts,
        "receipt": second["receipt"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n8n", type=Path, required=True)
    args = parser.parse_args()
    node = shutil.which("node")
    db_url = os.environ.get("DATABASE_URL")
    if node is None or not args.n8n.is_file() or not db_url:
        parser.error("Node, the installed n8n CLI path and DATABASE_URL are required")
    with tempfile.TemporaryDirectory(prefix="agency-onboarding-smoke-") as directory:
        result = smoke(node, args.n8n.resolve(), db_url, Path(directory))
    print(json.dumps(result, sort_keys=True))
    print(
        f"Native n8n: {result['n8n_executions']} executions, "
        f"{result['outbox_rows']} outbox row, {result['crm_receipts']} CRM receipt, "
        f"{result['held_outbox_rows'] + result['held_crm_receipts']} held effects"
    )


if __name__ == "__main__":
    main()
