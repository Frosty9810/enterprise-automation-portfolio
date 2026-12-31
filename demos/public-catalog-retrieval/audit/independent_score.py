"""Independent audit of a frozen corpus, labeled questions and a candidate's case rows.

Recalculate false answers on the public-record panel directly from individual decisions.

>>> query("scorecard.json",
...       "SELECT sum((value ->> '$.methods.f03.status') = 'answer'), "
...       "sum((value ->> '$.methods.bm25.status') = 'answer') "
...       "FROM json_each(?, '$.panels.records.cases') WHERE (value ->> '$.answerable') = 0")
[(1, 2)]
"""

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(records, description):
    indexed = {record["id"]: record for record in records}
    require(len(indexed) == len(records), f"duplicate {description} identity")
    return indexed


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def score(corpus, evaluation, scorecard):
    passages = unique(corpus["passages"], "passage")
    labels = unique(evaluation, "label")
    scored = unique(scorecard["cases"], "scored case")
    require(set(labels) == set(scored), "missing or extra scored identities")
    for passage in passages.values():
        require(digest(passage["text"].encode()) == passage["sha256"], "source hash mismatch")
    output = {}
    for method in ("f03", "bm25"):
        totals = dict.fromkeys(
            [
                "answerable",
                "unsupported",
                "answers",
                "top1_hits",
                "false_answers",
                "supported_citations",
            ],
            0,
        )
        recall_sum = Fraction(0)
        for key, source_label in labels.items():
            row = scored[key]
            if "publisher" in source_label:
                require(
                    row.get("publisher") == source_label["publisher"], f"{key}: altered publisher"
                )
            for field in ("question", "answerable", "gold_ids"):
                require(row[field] == source_label[field], f"{key}: altered label field {field}")
            gold = set(source_label["gold_ids"])
            require(len(gold) == len(source_label["gold_ids"]), f"{key}: duplicate gold ID")
            require(gold <= set(passages), f"{key}: unknown gold")
            require(bool(gold) is source_label["answerable"], f"{key}: inconsistent gold")
            totals["answerable" if gold else "unsupported"] += 1
            observed = row["methods"][method]
            ranks = observed["ranked_ids"]
            if method == "f03":
                require(ranks is None, f"{key}: F03 ranking invented")
            else:
                require(isinstance(ranks, list), f"{key}: ranked IDs missing")
                require(
                    len(ranks) <= 3 and len(set(ranks)) == len(ranks), f"{key}: invalid top three"
                )
                require(set(ranks) <= set(passages), f"{key}: unknown ranked ID")
                if gold:
                    recall_sum += Fraction(len(gold.intersection(ranks)), len(gold))
            citation = observed["citation"]
            if observed["status"] == "abstain":
                require(citation is None, f"{key}: abstention publishes a citation")
                continue
            require(
                observed["status"] == "answer" and isinstance(citation, dict),
                f"{key}: invalid answer",
            )
            cited = citation["id"]
            require(cited in passages, f"{key}: unknown citation")
            source = passages[cited]
            require(citation["quote"] == source["text"], f"{key}: changed citation text")
            require(citation["sha256"] == source["sha256"], f"{key}: changed citation digest")
            require(citation["url"] == source["url"], f"{key}: changed citation URL")
            if method == "f03":
                serialized = json.dumps(source["text"], ensure_ascii=False).encode()
                require(
                    citation.get("f03_evidence_sha256") == digest(serialized),
                    f"{key}: changed F03 evidence",
                )
            if method == "bm25":
                require(ranks and ranks[0] == cited, f"{key}: answer differs from first ranked ID")
            totals["answers"] += 1
            totals["false_answers"] += int(not gold)
            if cited in gold:
                totals["top1_hits"] += 1
                totals["supported_citations"] += 1
        if method == "bm25":
            totals["macro_recall_at_3"] = (
                float(recall_sum / totals["answerable"]) if totals["answerable"] else None
            )
        output[method] = totals
    return output


def check_reported(computed, claimed):
    for method, metrics in computed.items():
        counts = (
            ("first_citation_hit_rate", "top1_hits", "answerable"),
            ("unsupported_answer_rate", "false_answers", "unsupported"),
            ("citation_precision", "supported_citations", "answers"),
        )
        ratios = {name: metrics[a] / metrics[b] if metrics[b] else None for name, a, b in counts}
        for name, value in {**metrics, **ratios}.items():
            reported = claimed[method][name]
            if isinstance(value, float):
                require(
                    type(reported) in (int, float) and abs(reported - value) < 1e-10,
                    f"{method}: wrong {name}",
                )
            else:
                require(reported == value, f"{method}: wrong {name}, {reported} != {value}")


def pinned(path, expected_digest):
    raw = path.read_bytes()
    require(digest(raw) == expected_digest, f"scorecard uses different bytes for {path.name}")
    return json.loads(raw)


def audit(demo, scorecard):
    dev = pinned(demo / "inputs/usgs/development-labels.json", scorecard["development_sha256"])
    protocol = pinned(demo / "protocol.json", scorecard["protocol_sha256"])
    calibration = json.loads((demo / "calibration.json").read_bytes())
    require(calibration == scorecard["calibration"], "evaluation used a different calibration")
    require(
        calibration["threshold"] == scorecard["bm25_threshold"],
        "evaluation changed the locked threshold",
    )
    require(
        calibration["development_sha256"] == scorecard["development_sha256"],
        "development calibration changed",
    )
    trials = calibration["trials"]
    require(
        [x["threshold"] for x in trials] == protocol["threshold"]["candidates"],
        "calibration omitted candidate",
    )
    winner = max(
        trials, key=lambda x: (x["balanced_correctness"], -x["false_answers"], x["threshold"])
    )
    require(winner["threshold"] == scorecard["bm25_threshold"], "calibration tie policy differs")
    dev_ids = set(unique(dev, "development"))
    dev_questions = {x["question"].casefold().strip() for x in dev}
    require(
        set(scorecard["panels"]) == {"usgs", "records"}, "missing or unexpected evaluation panel"
    )
    verified = {}
    for panel, rows in scorecard["panels"].items():
        inputs = demo / "inputs" / panel
        catalog = pinned(inputs / "corpus.json", rows["corpus_sha256"])
        labels = pinned(inputs / "evaluation-labels.json", rows["evaluation_sha256"])
        ids = set(unique(labels, "evaluation"))
        questions = {x["question"].casefold().strip() for x in labels}
        require(not ids.intersection(dev_ids), "development/evaluation ID overlap")
        require(
            not questions.intersection(dev_questions), "development/evaluation question overlap"
        )
        verified[panel] = score(catalog, labels, rows)
        check_reported(verified[panel], rows["metrics"])
        groups = {x.get("publisher", "usgs") for x in labels}
        require(groups == set(rows["by_publisher"]), f"{panel}: publisher set differs")
        for publisher in sorted(groups):
            cohort = [x for x in labels if x.get("publisher", "usgs") == publisher]
            cases = [x for x in rows["cases"] if x["publisher"] == publisher]
            totals = score(catalog, cohort, {"cases": cases})
            check_reported(totals, rows["by_publisher"][publisher])
    return verified


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("scorecard", type=Path)
    parser.add_argument("--demo", type=Path, default=DEMO)
    args = parser.parse_args()
    result = audit(args.demo, json.loads(args.scorecard.read_bytes()))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
