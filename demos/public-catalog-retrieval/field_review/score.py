"""Run the pinned operator-assisted method, then independently score saved predictions.

Audit proposal precision after scoring by counting displayed decisions and
fully cited exact answers directly from the published case assessments.

>>> query("first-results.json",
...       "SELECT count(*), sum(value ->> '$.assessment.fully_cited_exact_display') "
...       "FROM json_each(?, '$.cases') WHERE value ->> '$.decision.disposition' = 'display'")
[(12, 12)]
"""

import argparse
import json
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
WITHHOLD = {"review", "abstain"}


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_new(path, data):
    serialized = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(serialized)


def unique_cases(rows):
    result = {row["id"]: row for row in rows}
    if len(rows) != len(result):
        raise ValueError("Duplicate case ID")
    return result


def verify_inputs(folder, *, include_labels):
    if digest(folder / "SHA256SUMS") != read(HERE / "method-pins.json")["frozen/SHA256SUMS"]:
        raise ValueError("Unrecognized frozen input manifest")
    manifest = {}
    for line in (folder / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        expected, name = line.split("  ", 1)
        manifest[name] = expected
    names = ["release.json", "operator-requests.json"]
    if include_labels:
        names.append("answer-key.json")
    for name in names:
        if digest(folder / name) != manifest[name]:
            raise ValueError(f"Frozen file differs: {name}")
    release = read(folder / "release.json")
    for name, source in release["native_sources"].items():
        path = folder / "native" / name
        if (
            digest(path) != manifest["native/" + name]
            or source["sha256"] != manifest["native/" + name]
        ):
            raise ValueError(f"Native source differs: {name}")
    return release


def predict(args):
    engine_path = HERE / "engine.py"
    if digest(engine_path) != args.engine_sha256:
        raise ValueError("Engine differs from the supplied frozen SHA-256")
    release = verify_inputs(args.frozen, include_labels=False)
    from engine import review_request

    requests = read(args.frozen / "operator-requests.json")
    unique_cases(requests)
    cases = []
    for req in requests:
        try:
            decision = review_request(req, args.frozen / "release.json", args.frozen / "native")
            if not isinstance(decision, dict):
                raise TypeError("review_request returned a non-object")
        except Exception as exc:  # noqa: BLE001 - a failed case must remain visible in the score.
            # Preserve failed cases in the denominator. An exception earns no review credit.
            decision = {"disposition": "error", "reason": f"{type(exc).__name__}: {exc}"}
        cases.append({"id": req["id"], "publisher": req["publisher"], "decision": decision})
    return {
        "release_id": release["release_id"],
        "engine_sha256": args.engine_sha256,
        "release_sha256": digest(args.frozen / "release.json"),
        "requests_sha256": digest(args.frozen / "operator-requests.json"),
        "cases": cases,
    }


def citation_checks(decision, records, release, release_hash, accepted):
    record = records.get(decision.get("record"))
    if record is None:
        return None
    source = release["native_sources"][record["source"]]
    citation = decision.get("provenance") or {}
    pointer = decision.get("native_pointer")
    row_prefix = record["locator"] + "/"
    # Both JSON pointers and Census STATE=XX/COLUMN use the slash delimiter.
    # NOAA can also cite station metadata or parameters of the native query.
    native_field = None
    if isinstance(pointer, str) and pointer.startswith(row_prefix):
        native_field = pointer[len(row_prefix) :]
    elif record["publisher"] == "noaa":
        if pointer in ("/metadata/name", "/metadata/id"):
            native_field = pointer[1:]
        elif pointer in ("url.query.units", "url.query.product", "url.query.datum"):
            native_field = "query/" + pointer.rsplit(".", 1)[1]
    checks = {
        "release_id": citation.get("release_id") == release["release_id"],
        "release_sha256": citation.get("release_sha256") == release_hash,
        "source_file": citation.get("source") == record["source"],
        "sha256": citation.get("sha256") == source["sha256"],
        "url": citation.get("url") in {source["url"], source["effective_url"]},
        "bytes": citation.get("bytes") == source["bytes"],
        "observation_utc": citation.get("observed_utc")
        == record["observation_utc"]
        == source["observed_utc"],
        "record_id": citation.get("record_id") == record["id"],
        "identity": citation.get("identity") == record["identity"],
        "grain": citation.get("grain") == record["grain"],
        "locator": citation.get("locator") == record["locator"],
        "accepted_native_pointer": citation.get("native_pointer") == pointer
        and (record["id"], pointer) in accepted,
        "native_field": bool(native_field) and citation.get("native_field") == native_field,
    }
    if record["publisher"] == "noaa":
        for key in ("product", "datum", "query_units"):
            checks[key] = citation.get(key) == record[key]
    return checks


def judge_case(req, gold, decision, records, release, release_hash):
    display = decision.get("disposition") == "display"
    withheld = decision.get("disposition") in WITHHOLD
    answerable = gold["answerable"]
    accepted = {(row["record"], row["native_pointer"]) for row in gold["accepted_evidence"]}
    accepted_ids = {record for record, _ in accepted}
    eligible = decision.get("eligible_records")
    if eligible is not None and not isinstance(eligible, list):
        raise ValueError("eligible_records must be a list when reported")
    record = decision.get("record")
    pointer = decision.get("native_pointer")
    checks = None
    citation = (
        citation_checks(decision, records, release, release_hash, accepted) if display else None
    )
    if answerable and display:
        checks = {
            "requested_field": decision.get("field") == req["operator"]["requested_field"],
            "exact_value": "value" in decision and decision["value"] == gold["expected_value"],
            "exact_unit": "unit" in decision and decision["unit"] == gold["expected_unit"],
            "accepted_record": record in accepted_ids,
            "accepted_record_and_pointer": (record, pointer) in accepted,
        }
    exact = checks is not None and all(checks.values())
    fully_cited = exact and bool(citation) and all(citation.values())
    return {
        "disposition": decision.get("disposition"),
        "reason": decision.get("reason"),
        "eligible_accepted_record": (
            bool(accepted_ids.intersection(eligible))
            if answerable and eligible is not None
            else None
        ),
        "exact_checks": checks,
        "citation_checks": citation,
        "exact_field_value_unit_source_display": exact,
        "fully_cited_exact_display": fully_cited,
        "false_display": display and not fully_cited,
        "supported_withheld": answerable and withheld,
        "unsupported_withheld": not answerable and withheld,
        "decision_error": not display and not withheld,
    }


def canonical_passages(folder):
    # Reuse the frozen adapter's native-file, locator and identity checks and
    # exact card serialization. Neither requests nor saved retrievals enter it.
    program = (
        "import { buildPassages } from './baselines.mjs';"
        "console.log(JSON.stringify(buildPassages(process.argv[1]).passages));"
    )
    data = subprocess.check_output(
        ["node", "--input-type=module", "-e", program, str(folder.resolve())], cwd=HERE
    )
    return unique_cases(json.loads(data))


def verify_baseline_citation(method, citation, passages, case_id):
    record = citation.get("id") if isinstance(citation, dict) else None
    passage = passages.get(record) if isinstance(record, str) else None
    if passage is None:
        raise ValueError(f"Unknown citation record for {case_id}/{method}")
    quote = passage["text"]
    expected = {
        "id": record,
        "quote": quote,
        "sha256": passage["sha256"],
        "url": passage["url"],
        **passage["provenance"],
    }
    if method == "f03":
        expected["f03_evidence_sha256"] = sha256(
            json.dumps(quote, ensure_ascii=False).encode()
        ).hexdigest()
    if citation != expected:
        raise ValueError(f"Citation differs from indexed native evidence for {case_id}/{method}")
    return record


def judge_baseline(req, gold, baseline, passages):
    if baseline["publisher"] != req["publisher"] or baseline["question"] != req["question"]:
        raise ValueError(f"Baseline question or publisher differs for {req['id']}")
    accepted = {row["record"] for row in gold["accepted_evidence"]}
    if set(baseline["methods"]) != {"bm25", "f03"}:
        raise ValueError(f"Missing or unknown baseline method for {req['id']}")
    results = {}
    for name, original in baseline["methods"].items():
        status = original["status"]
        if status not in {"answer", "abstain"}:
            raise ValueError(f"Unknown retrieval status for {name}: {status}")
        citation = original["citation"]
        if (citation is not None) != (status == "answer"):
            raise ValueError(f"Retrieval citation/status disagree for {name}")
        returned_record = (
            verify_baseline_citation(name, citation, passages, req["id"])
            if citation is not None
            else None
        )
        ranked = original["ranked_ids"]
        if name == "f03" and ranked is not None:
            raise ValueError(f"Unexpected F03 ranked records for {req['id']}")
        if name == "bm25" and (
            not isinstance(ranked, list)
            or len(ranked) > 3
            or not all(isinstance(item, str) and item in passages for item in ranked)
            or len(set(ranked)) != len(ranked)
            or (returned_record is not None and ranked[:1] != [returned_record])
        ):
            raise ValueError(f"Invalid BM25 ranked records for {req['id']}")
        results[name] = {
            "output": original,
            "accepted_record_returned": returned_record in accepted,
            "unsupported_record_returned": not gold["answerable"] and returned_record is not None,
            "accepted_record_in_top3": (
                bool(accepted.intersection(ranked[:3]))
                if ranked is not None and gold["answerable"]
                else None
            ),
        }
    return results


def counts(cases):
    n = len(cases)
    answerable = sum(row["gold"]["answerable"] for row in cases)
    judges = [row["assessment"] for row in cases]
    displayed = sum(j["disposition"] == "display" for j in judges)
    exact = sum(j["exact_field_value_unit_source_display"] for j in judges)
    fully_cited = sum(j["fully_cited_exact_display"] for j in judges)
    result = {
        "cases": n,
        "supported": answerable,
        "unsupported": n - answerable,
        "displayed": displayed,
        "exact_displays": exact,
        "fully_cited_exact_displays": fully_cited,
        "exact_displays_with_faulty_provenance": exact - fully_cited,
        "false_displays": sum(j["false_display"] for j in judges),
        "unsupported_displays": sum(
            not row["gold"]["answerable"] and row["assessment"]["disposition"] == "display"
            for row in cases
        ),
        "supported_withheld": sum(j["supported_withheld"] for j in judges),
        "unsupported_withheld": sum(j["unsupported_withheld"] for j in judges),
        "decision_errors": sum(j["decision_error"] for j in judges),
        "supported_with_accepted_record_eligible": sum(
            j["eligible_accepted_record"] is True for j in judges
        ),
        "supported_with_eligibility_reported": sum(
            j["eligible_accepted_record"] is not None for j in judges
        ),
        "proposal_precision": fully_cited / displayed if displayed else None,
        "supported_exact_coverage": exact / answerable if answerable else None,
        "supported_fully_cited_coverage": fully_cited / answerable if answerable else None,
        "dispositions": dict(Counter(str(j["disposition"]) for j in judges)),
        "withhold_reasons": dict(
            Counter(str(j["reason"]) for j in judges if j["disposition"] in WITHHOLD)
        ),
    }
    if cases and "baselines" in cases[0]:
        result["record_retrieval"] = {}
        for method in cases[0]["baselines"]:
            items = [row["baselines"][method] for row in cases]
            result["record_retrieval"][method] = {
                "records_returned": sum(item["output"]["status"] == "answer" for item in items),
                "accepted_record_returned": sum(item["accepted_record_returned"] for item in items),
                "unsupported_record_returned": sum(
                    item["unsupported_record_returned"] for item in items
                ),
                "supported_with_top3_reported": sum(
                    item["accepted_record_in_top3"] is not None for item in items
                ),
                "accepted_record_in_top3": sum(
                    item["accepted_record_in_top3"] is True for item in items
                ),
            }
    return result


def score(args):
    release = verify_inputs(args.frozen, include_labels=True)
    records = {r["id"]: r for r in release["index"]}
    requests = unique_cases(read(args.frozen / "operator-requests.json"))
    labels = unique_cases(read(args.frozen / "answer-key.json"))
    predictions = read(args.predictions)
    release_hash = digest(args.frozen / "release.json")
    if (
        predictions["release_id"] != release["release_id"]
        or predictions["release_sha256"] != release_hash
    ):
        raise ValueError("Predictions and release differ")
    if predictions["requests_sha256"] != digest(args.frozen / "operator-requests.json"):
        raise ValueError("Predictions and request file differ")
    outputs = unique_cases(predictions["cases"])
    if requests.keys() != labels.keys() or labels.keys() != outputs.keys():
        raise ValueError("Requests, labels and predictions must cover identical case IDs")
    baseline_rows = None
    if args.baseline:
        baseline = read(args.baseline)
        baseline_rows = unique_cases(baseline["cases"])
        if (
            baseline["release_id"] != release["release_id"]
            or baseline_rows.keys() != requests.keys()
        ):
            raise ValueError("Baseline release or case IDs differ")
        passages = canonical_passages(args.frozen)
    cases = []
    for case_id, req in requests.items():
        out = outputs[case_id]
        if req["publisher"] != out["publisher"]:
            raise ValueError(f"Publisher differs for {case_id}")
        gold = labels[case_id]
        row = {
            "id": case_id,
            "publisher": req["publisher"],
            "question": req["question"],
            "operator": req["operator"],
            "gold": gold,
            "decision": out["decision"],
            "assessment": judge_case(req, gold, out["decision"], records, release, release_hash),
        }
        if baseline_rows is not None:
            row["baselines"] = judge_baseline(req, gold, baseline_rows[case_id], passages)
        cases.append(row)
    return {
        "release_id": release["release_id"],
        "engine_sha256": predictions["engine_sha256"],
        "release_sha256": predictions["release_sha256"],
        "requests_sha256": predictions["requests_sha256"],
        "labels_sha256": digest(args.frozen / "answer-key.json"),
        "predictions_sha256": digest(args.predictions),
        "baseline_sha256": digest(args.baseline) if args.baseline else None,
        "metric_definitions": {
            "exact_displays": "Literal requested field, value and unit plus a gold-accepted (record, native pointer) pair.",
            "fully_cited_exact_displays": "Exact displays whose complete emitted citation agrees with the pinned release, record identity, capture and accepted native field.",
            "false_displays": "All displays that fail either exact-answer or full-provenance checks, including displays on unsupported requests.",
            "proposal_precision": "Fully cited exact displays divided by all displays; null when no proposals were displayed.",
            "supported_fully_cited_coverage": "Fully cited exact displays divided by supported requests.",
            "record_retrieval": "Original question-only methods receive record-level credit only. Top-three membership is checked even when a ranker withholds its top record.",
        },
        "overall": counts(cases),
        "by_publisher": {
            p: counts([row for row in cases if row["publisher"] == p])
            for p in sorted({row["publisher"] for row in cases})
        },
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", help="Produce immutable predictions before opening the answer key"
    )
    run.add_argument("--engine-sha256", required=True)
    grade = commands.add_parser("score", help="Join saved predictions and gold evidence by case ID")
    grade.add_argument("--predictions", type=Path, required=True)
    grade.add_argument("--baseline", type=Path)
    for command in (run, grade):
        command.add_argument("--frozen", type=Path, default=HERE / "frozen")
        command.add_argument("--out", type=Path, required=True, help="New output file")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Output file already exists")
    report = predict(args) if args.command == "run" else score(args)
    write_new(args.out, report)
    print(f"{args.command}: {len(report['cases'])} cases written to {args.out}")


if __name__ == "__main__":
    main()
