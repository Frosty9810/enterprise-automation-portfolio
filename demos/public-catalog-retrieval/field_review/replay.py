"""Replay the original sources and compare the maintained implementation on the same inputs.

>>> query("method-pins.json", "SELECT count(*) FROM json_each(?) "
...       "WHERE key IN ('engine.py','baselines.mjs','score.py') AND length(value) = 64")
[(3,)]
"""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "frozen"
PINS_SHA256 = "2df929c8e10f22e1cf6c76bcdab5edcc5f18648f067fab2fc70e2b7c5327998c"
FIRST_SHA256 = "5c6de3566c019fb93a7decfd7fdfe229992d9b5efbc12e3296044150043f7956"
PYTHON_SOURCES = ("engine.py", "score.py", "test_engine.py", "test_score.py")


def verified_bytes(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Pinned evidence or method changed: {path.name}")
    return data


def restore_sources(archive, pins, destination):
    sources = json.loads(archive.read_bytes())
    if set(sources) != set(PYTHON_SOURCES):
        raise ValueError("Unexpected file list in the original Python source archive")
    encoded = {name: sources[name].encode("utf-8") for name in PYTHON_SOURCES}
    for name, data in encoded.items():
        if hashlib.sha256(data).hexdigest() != pins[name]:
            raise ValueError(f"Archived source differs from its original pin: {name}")
    destination.mkdir()
    for name, data in encoded.items():
        (destination / name).write_bytes(data)


def read_run(engine_hash, predictions_path, scores_path, baseline_hash):
    raw = predictions_path.read_bytes()
    predictions = json.loads(raw)
    scores = json.loads(scores_path.read_bytes())
    if predictions["engine_sha256"] != engine_hash or scores["engine_sha256"] != engine_hash:
        raise ValueError("The recorded engine digest differs from the engine that ran")
    if scores["predictions_sha256"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("The recorded predictions digest differs from the predictions that ran")
    if scores["baseline_sha256"] != baseline_hash:
        raise ValueError("The recorded baseline digest differs from the baseline that ran")
    return predictions, scores


def run_method(code_dir, output_dir, baseline):
    output_dir.mkdir()
    predictions = output_dir / "predictions.json"
    scores = output_dir / "scores.json"
    scorer = [sys.executable, "-B", code_dir / "score.py"]
    engine_hash = hashlib.sha256((code_dir / "engine.py").read_bytes()).hexdigest()
    baseline_hash = hashlib.sha256(baseline.read_bytes()).hexdigest()
    subprocess.run(
        [*scorer, "run", "--frozen", FROZEN, "--engine-sha256", engine_hash, "--out", predictions],
        check=True,
    )
    subprocess.run(
        [
            *scorer,
            "score",
            "--frozen",
            FROZEN,
            "--predictions",
            predictions,
            "--baseline",
            baseline,
            "--out",
            scores,
        ],
        check=True,
    )
    return read_run(engine_hash, predictions, scores, baseline_hash)


def compare_results(original, maintained, identity_fields):
    # Only top-level execution hashes were independently verified against the run's bytes.
    expected = original | {field: maintained[field] for field in identity_fields}
    if json.dumps(expected, sort_keys=True, allow_nan=False) != json.dumps(
        maintained, sort_keys=True, allow_nan=False
    ):
        raise ValueError("Maintained implementation differs from the original run")


def main():
    pins = json.loads(verified_bytes(HERE / "method-pins.json", PINS_SHA256))
    first = verified_bytes(HERE / "first-results.json", FIRST_SHA256)
    for name, expected in pins.items():
        if name not in PYTHON_SOURCES:
            verified_bytes(HERE / name, expected)
    for line in (FROZEN / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        expected, name = line.split("  ", 1)
        verified_bytes(FROZEN / name, expected)

    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary).resolve()
        original = work / "original-sources"
        restore_sources(HERE / "first-python-sources.json", pins, original)
        subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "test_engine", "test_score"],
            cwd=original,
            check=True,
        )
        baseline = work / "baseline.json"
        retrieve = ["node", HERE / "baselines.mjs", FROZEN, FROZEN / "operator-requests.json"]
        with baseline.open("xb") as stream:
            subprocess.run(retrieve, check=True, stdout=stream)
        reversed_index = subprocess.check_output([*retrieve, "--reverse-index"])
        if json.loads(reversed_index) != json.loads(baseline.read_bytes()):
            raise ValueError("Reversing the index changed baseline evidence")

        historical = work / "first-run"
        first_predictions, first_score = run_method(original, historical, baseline)
        if (historical / "scores.json").read_bytes() != first:
            raise ValueError("The original sources did not reproduce the first score byte for byte")
        predictions, score = run_method(HERE, work / "maintained-run", baseline)
        compare_results(first_predictions, predictions, ("engine_sha256",))
        compare_results(first_score, score, ("engine_sha256", "predictions_sha256"))
        print(
            f"Reproduced the first score byte for byte. The maintained implementation matched all "
            f"{len(score['cases'])} decisions, scores and both text-only baselines."
        )


if __name__ == "__main__":
    main()
