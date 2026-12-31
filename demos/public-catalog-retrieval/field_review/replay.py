"""Reproduce the first held-out decisions, baseline citations and per-case scores offline."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
FROZEN = HERE / "frozen"


def main():
    pins = json.loads((HERE / "method-pins.json").read_bytes())
    for relative, expected in pins.items():
        actual = hashlib.sha256((HERE / relative).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Pinned evidence or method changed: {relative}")

    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        baseline = work / "baseline.json"
        predictions = work / "predictions.json"
        scores = work / "scores.json"
        retrieve = ["node", HERE / "baselines.mjs", FROZEN, FROZEN / "operator-requests.json"]
        with baseline.open("xb") as stream:
            subprocess.run(retrieve, check=True, stdout=stream)
        reversed_index = subprocess.check_output([*retrieve, "--reverse-index"])
        if json.loads(reversed_index) != json.loads(baseline.read_bytes()):
            raise ValueError("Reversing the index changed baseline evidence")

        scorer = [sys.executable, "-B", HERE / "score.py"]
        subprocess.run([*scorer, "run", "--engine-sha256", pins["engine.py"], "--out", predictions], check=True)
        subprocess.run([*scorer, "score", "--predictions", predictions, "--baseline", baseline, "--out", scores], check=True)
        if scores.read_bytes() != (HERE / "first-results.json").read_bytes():
            raise ValueError("The recomputed cases or scores differ from the first run")
        report = json.loads(scores.read_bytes())
        print(f"Reproduced {len(report['cases'])} held-out decisions and both text-only baselines.")


if __name__ == "__main__":
    main()
