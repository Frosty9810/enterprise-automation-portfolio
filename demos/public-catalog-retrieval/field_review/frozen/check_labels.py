"""Validate frozen label structure and dereference exact native values for positive cases."""

import csv
import io
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(name):
    return json.loads((ROOT / name).read_bytes())


def dereference(source, pointer):
    for token in pointer.split("/")[1:]:
        source = source[int(token)] if isinstance(source, list) else source[token]
    return source


def main():
    release = read("release.json")
    records = {row["id"]: row for row in release["index"]}
    check(len(records) == len(release["index"]) == 11, "Wrong indexed record IDs")
    for file, info in release["native_sources"].items():
        data = (ROOT / "native" / file).read_bytes()
        check(len(data) == info["bytes"] and sha256(data).hexdigest() == info["sha256"], file)

    requests = read("operator-requests.json")
    key = read("answer-key.json")
    by_id = {row["id"]: row for row in requests}
    check(set(by_id) == {row["id"] for row in key} and len(by_id) == len(key) == len(requests) == 24, "Case IDs")
    check(len({row["question"].casefold() for row in requests}) == 24, "Duplicate questions")
    counts = Counter()
    for case in key:
        req = by_id[case["id"]]
        counts[req["publisher"], case["answerable"]] += 1
        if not case["answerable"]:
            check(case["accepted_evidence"] == [] and bool(case["missing_fact"]), "Incomplete absence rationale")
            check(all(records[k]["publisher"] == req["publisher"] for k in case["inspected_records"]), "Wrong inspected source")
            continue
        check(case["expected_unit"] == req["operator"]["requested_unit"], "Unit differs from operator's request")
        for evidence in case["accepted_evidence"]:
            record = records[evidence["record"]]
            check(record["publisher"] == req["publisher"], "Wrong publisher")
            filename = record["source"]
            pointer = evidence["native_pointer"]
            raw = (ROOT / "native" / filename).read_bytes()
            if filename.endswith(".json"):
                check(pointer.startswith(record["locator"] + "/"), "Evidence outside indexed record")
                value = dereference(json.loads(raw), pointer)
            else:
                selector, field = pointer.split("/")
                check(selector == record["locator"], "Evidence outside indexed Census row")
                expected_state = selector.split("=")[1]
                rows = [r for r in csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="|") if r["STATE"] == expected_state]
                check(len(rows) == 1, "Census identity missing or duplicated")
                value = rows[0][field]
            check(value == case["expected_value"], case["id"] + " differs from native bytes")
    check(counts == Counter({(p, support): 4 for p in ("worldbank", "noaa", "census") for support in (True, False)}),
          "Publisher/answerability quota")
    checks = ROOT / "SHA256SUMS"
    for line in checks.read_text(encoding="ascii").splitlines():
        expected, path = line.split("  ", 1)
        check(sha256((ROOT / path).read_bytes()).hexdigest() == expected, path + " differs from frozen manifest")
    print("24 case IDs verified; 4 positive and 4 negative per publisher; 12 exact native values and all release hashes matched.")


if __name__ == "__main__":
    main()
