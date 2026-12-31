"""Run a checkpoint step or compare both proposal paths."""

import argparse
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from advanced.recovery import Arguments, Grant, run
from app.__main__ import FIXTURES, ledger, prepare, read_state

HERE = Path(__file__).resolve().parent


def compare():
    results = []
    with TemporaryDirectory() as tmp:
        for label, incident, provider in [
            ("grounded", FIXTURES / "incident.json", FIXTURES / "provider.json"),
            ("bad_quote", FIXTURES / "incident.json", HERE / "bad_quote.json"),
        ]:
            source = FIXTURES / "runbooks.json"
            for mode in ("baseline", "advanced"):
                path = Path(tmp) / f"{label}-{mode}.sqlite3"
                start = perf_counter()
                attempts = calls = 0
                if mode == "baseline":
                    with ledger(path) as db:
                        prepare(db, incident, source, provider)
                else:
                    request = Grant(
                        principal="demo-reader",
                        tool="lookup_runbook",
                        topic="partner-webhook-504",
                        runbook_id="INT-07",
                    )
                    for step in ("start", "resume", "resume"):
                        receipt = run(
                            path, step, incident, source, provider, HERE / "grants.json", request
                        )
                    attempts, calls = receipt["attempts"], receipt["calls"]
                elapsed = perf_counter() - start
                with ledger(path) as db:
                    decision = read_state(db)["proposal"]["decision"]
                results.append(
                    dict(
                        label=label,
                        mode=mode,
                        seconds=elapsed,
                        attempts=attempts,
                        calls=calls,
                        status=decision["status"],
                        reason=decision.get("reason"),
                    )
                )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("compare")
    for name in ("start", "resume"):
        sub = commands.add_parser(name)
        sub.add_argument("--db", required=True, type=Path)
        sub.add_argument("--incident", type=Path, default=FIXTURES / "incident.json")
        sub.add_argument("--runbooks", type=Path, default=FIXTURES / "runbooks.json")
        sub.add_argument("--provider", type=Path, default=FIXTURES / "provider.json")
        sub.add_argument("--policy", type=Path, default=HERE / "grants.json")
        sub.add_argument("--principal", default="demo-reader")
        sub.add_argument("--tool", default="lookup_runbook")
        sub.add_argument(
            "--arguments", default='{"topic":"partner-webhook-504","runbook_id":"INT-07"}'
        )
    args = parser.parse_args()
    try:
        if args.command == "compare":
            result = compare()
        else:
            arguments = Arguments.model_validate_json(args.arguments)
            request = Grant(principal=args.principal, tool=args.tool, **arguments.model_dump())
            result = run(
                args.db,
                args.command,
                args.incident,
                args.runbooks,
                args.provider,
                args.policy,
                request,
            )
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
