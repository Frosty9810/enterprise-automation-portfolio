"""Scripted review in a disposable lab; requires the repository n8n install."""

import csv
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from service import HERE, server

base = "http://127.0.0.1:5681"


def post(path, data):
    with urlopen(
        Request(base + path, json.dumps(data).encode(), {"Content-Type": "application/json"}),
        timeout=15,
    ) as response:
        return json.load(response)


def inspect():
    return post(
        "/graphql",
        {
            "operationName": "Inspect",
            "query": """
                query Ping { __typename }
                query Inspect($event: ID!) {
                    case(event: $event) {
                        status digest deliveries
                        proposal { reviewer citations { id section revision instruction } }
                        receipt {
                            receiptId recordId before { Priority } patch { Priority OwnerId }
                            attempts localEffects history { kind }
                        }
                    }
                }
            """,
            "variables": {"event": "evt_demo"},
        },
    )["data"]["case"]


def smoke():
    cli = ["node", HERE.parent / "n8n.mjs"]
    subprocess.run(
        [*cli, "import:workflow", f"--input={HERE / 'intake.json'}"], check=True, timeout=180
    )
    for _ in range(2):
        subprocess.run(
            [*cli, "execute", "--id=BillingRecovery1", "--rawOutput"], check=True, timeout=180
        )
    row = inspect()
    assert (row["deliveries"], row["status"], row["receipt"]["localEffects"]) == (2, "review", 0)
    assert row["proposal"]["citations"][0]["id"] == "AR-04"
    decision = dict(
        event="evt_demo",
        digest=row["digest"],
        reviewer="revops-reviewer",
        action="approve",
        outcome="timeout_after",
    )
    assert post("/decision", decision)["status"] == "uncertain"
    post("/decision", decision | {"action": "reconcile"})
    final = inspect()
    assert (
        final["status"] == "completed"
        and final["receipt"]["attempts"] == final["receipt"]["localEffects"] == 1
    )
    with urlopen(base + "/metrics.csv", timeout=10) as response:
        metrics = list(csv.DictReader(response.read().decode().splitlines()))
    assert metrics == [dict(status="completed", cases="1", replays="1", observed_effects="1")]
    print(json.dumps({"case": final, "metrics": metrics}))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, server(Path(tmp)) as app:

        def run():
            try:
                smoke()
            finally:
                app.shutdown()

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(run)
                app.serve_forever()
                future.result()
        finally:
            app.ledger.db.close()
