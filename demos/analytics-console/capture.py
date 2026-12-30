"""Capture the actual local analytics CLI's before and after review reports."""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "langgraph-analytics" / "analytics.py"


def run(*args):
    output = subprocess.check_output(
        [sys.executable, str(CLI), *args], text=True, encoding="utf-8", timeout=30
    )
    return json.loads(output)


def main():
    run("prepare")
    pending = run("start", "daily", "2025-01-01", "2025-02-01")
    if pending["status"] != "waiting_review":
        raise ValueError("expected a pending review")
    completed = run("resume", pending["thread_id"], "approve")
    if completed["status"] != "complete" or completed["result"]["count"] != 7:
        raise ValueError("expected the verified seven-event snapshot")
    output = HERE / "reports"
    output.mkdir(exist_ok=True)
    for name, payload in (("pending", pending), ("approved", completed)):
        (output / (name + ".json")).write_text(json.dumps(payload) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

