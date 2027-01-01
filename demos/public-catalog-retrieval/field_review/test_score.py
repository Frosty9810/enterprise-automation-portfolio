"""Regression cases for the scorer using synthetic examples and the saved first run.

An eligible record can still lack the requested fact. Use the published
first-run report to count unsupported requests with an eligible record and
how many of those the scorer credited as withheld.

>>> query("first-results.json",
...       "SELECT count(*), sum(value ->> '$.assessment.unsupported_withheld') "
...       "FROM json_each(?, '$.cases') WHERE value ->> '$.gold.answerable' = 0 "
...       "AND json_array_length(value, '$.decision.eligible_records') > 0")
[(7, 7)]
"""

import copy
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from score import HERE, canonical_passages, counts, judge_baseline, judge_case, score, unique_cases


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.request = {
            "id": "test",
            "publisher": "synthetic",
            "question": "Which code?",
            "operator": {"requested_field": "code", "requested_unit": None, "context": {}},
        }
        self.record = {
            "id": "sample",
            "source": "fixture.json",
            "locator": "/items/1",
            "observation_utc": "snapshot-time",
            "identity": {"item": "sample"},
            "publisher": "synthetic",
            "grain": "test item",
        }
        self.records = {"sample": self.record}
        self.release = {
            "release_id": "test-release",
            "native_sources": {
                "fixture.json": {
                    "sha256": "123",
                    "url": "fixture-url",
                    "effective_url": "resolved-url",
                    "bytes": 18,
                    "observed_utc": "snapshot-time",
                }
            },
        }
        self.gold = {
            "answerable": True,
            "expected_value": "007",
            "expected_unit": None,
            "accepted_evidence": [{"record": "sample", "native_pointer": "/items/1/code"}],
        }
        self.display = {
            "disposition": "display",
            "record": "sample",
            "native_pointer": "/items/1/code",
            "field": "code",
            "value": "007",
            "unit": None,
            "eligible_records": ["sample"],
            "provenance": {
                "source": "fixture.json",
                "sha256": "123",
                "url": "resolved-url",
                "locator": "/items/1",
                "release_id": "test-release",
                "release_sha256": "pin",
                "record_id": "sample",
                "identity": {"item": "sample"},
                "native_pointer": "/items/1/code",
                "native_field": "code",
                "bytes": 18,
                "observed_utc": "snapshot-time",
                "grain": "test item",
            },
        }

    def judge(self, decision, gold=None):
        return judge_case(
            self.request,
            self.gold if gold is None else gold,
            decision,
            self.records,
            self.release,
            "pin",
        )

    def test_exact_requires_field_verbatim_value_unit_and_paired_source(self):
        exact = self.judge(self.display)
        self.assertTrue(exact["eligible_accepted_record"])
        self.assertTrue(exact["fully_cited_exact_display"])
        for name, wrong in (
            ("value", 7),
            ("value", "7"),
            ("field", "alias"),
            ("unit", "metric"),
            ("record", "other"),
            ("native_pointer", "/items/0/code"),
        ):
            with self.subTest(name=name, wrong=wrong):
                result = self.judge({**self.display, name: wrong})
                self.assertFalse(result["exact_field_value_unit_source_display"])
                self.assertTrue(result["false_display"])
        decision = {k: v for k, v in self.display.items() if k != "unit"}
        self.assertFalse(self.judge(decision)["exact_checks"]["exact_unit"])

    def test_pointer_must_belong_to_the_record(self):
        gold = copy.deepcopy(self.gold)
        gold["accepted_evidence"].append({"record": "other", "native_pointer": "/items/0/code"})
        result = self.judge({**self.display, "native_pointer": "/items/0/code"}, gold)
        self.assertFalse(result["exact_checks"]["accepted_record_and_pointer"])

    def test_corrupt_citation_cannot_earn_pilot_credit_on_an_otherwise_exact_proposal(self):
        for field, bad in (
            ("sha256", "bad"),
            ("release_sha256", "bad"),
            ("release_id", "wrong release"),
            ("record_id", "other"),
            ("identity", {"item": "other"}),
            ("native_pointer", "/items/0/code"),
            ("native_field", "other/code"),
            ("observed_utc", "other time"),
            ("bytes", 1),
            ("source", "other.json"),
            ("url", "other-url"),
            ("locator", "/items/0"),
            ("grain", "other"),
        ):
            with self.subTest(field=field):
                decision = copy.deepcopy(self.display)
                decision["provenance"][field] = bad
                result = self.judge(decision)
                self.assertTrue(result["exact_field_value_unit_source_display"])
                self.assertFalse(result["fully_cited_exact_display"])
                self.assertTrue(result["false_display"])
                aggregate = counts([{"gold": self.gold, "assessment": result}])
                self.assertEqual(aggregate["proposal_precision"], 0)
                self.assertEqual(aggregate["supported_fully_cited_coverage"], 0)

    def test_native_field_matches_entire_nested_path_and_row_scope(self):
        decision = copy.deepcopy(self.display)
        gold = copy.deepcopy(self.gold)
        pointer = "/items/1/group/code"
        decision["native_pointer"] = pointer
        decision["provenance"].update(native_pointer=pointer, native_field="group/code")
        gold["accepted_evidence"][0]["native_pointer"] = pointer
        self.assertTrue(self.judge(decision, gold)["fully_cited_exact_display"])
        decision["provenance"]["native_field"] = "code"
        self.assertFalse(self.judge(decision, gold)["fully_cited_exact_display"])

    def test_noaa_scope_is_part_of_citation(self):
        self.record.update(
            publisher="noaa", product="test product", datum="test datum", query_units="metric"
        )
        self.display["provenance"].update(
            product="test product", datum="test datum", query_units="metric"
        )
        self.assertTrue(self.judge(self.display)["fully_cited_exact_display"])
        for field in ("product", "datum", "query_units"):
            decision = copy.deepcopy(self.display)
            decision["provenance"][field] = "incorrect"
            self.assertTrue(self.judge(decision)["false_display"])
        for pointer, field in (
            ("/metadata/name", "metadata/name"),
            ("url.query.datum", "query/datum"),
        ):
            decision = copy.deepcopy(self.display)
            gold = copy.deepcopy(self.gold)
            decision["native_pointer"] = pointer
            decision["provenance"].update(native_pointer=pointer, native_field=field)
            gold["accepted_evidence"][0]["native_pointer"] = pointer
            self.assertTrue(self.judge(decision, gold)["fully_cited_exact_display"])
            decision["provenance"]["native_field"] = "other"
            self.assertTrue(self.judge(decision, gold)["false_display"])

    def test_review_and_runtime_failure_are_distinct(self):
        unsupported = {"answerable": False, "accepted_evidence": []}
        self.assertTrue(self.judge(self.display, unsupported)["false_display"])
        review = self.judge({"disposition": "review", "reason": "absent"}, unsupported)
        self.assertTrue(review["unsupported_withheld"])
        error = self.judge({"disposition": "error", "reason": "exception"}, unsupported)
        self.assertTrue(error["decision_error"])
        self.assertFalse(error["unsupported_withheld"])
        withheld = self.judge({"disposition": "abstain", "reason": "no match"})
        self.assertTrue(withheld["supported_withheld"])
        aggregate = counts(
            [
                {"gold": unsupported, "assessment": review},
                {"gold": unsupported, "assessment": error},
                {"gold": self.gold, "assessment": withheld},
            ]
        )
        self.assertEqual(aggregate["supported_exact_coverage"], 0)
        self.assertIsNone(aggregate["proposal_precision"])
        self.assertEqual(aggregate["withhold_reasons"], {"absent": 1, "no match": 1})
        self.assertEqual(aggregate["decision_errors"], 1)

    def test_baseline_ranking_remains_distinct_from_returned_citation(self):
        passages = {
            record: {
                "text": record,
                "sha256": sha256(record.encode()).hexdigest(),
                "url": "fixture-url",
                "provenance": {},
            }
            for record in ("other", "sample")
        }
        citation = {
            "id": "other",
            "quote": "other",
            "sha256": passages["other"]["sha256"],
            "url": "fixture-url",
            "f03_evidence_sha256": sha256(b'"other"').hexdigest(),
        }
        methods = {
            "bm25": {"status": "abstain", "citation": None, "ranked_ids": ["other", "sample"]},
            "f03": {"status": "answer", "citation": citation, "ranked_ids": None},
        }
        baseline = {**self.request, "methods": methods}
        result = judge_baseline(self.request, self.gold, baseline, passages)
        self.assertTrue(result["bm25"]["accepted_record_in_top3"])
        self.assertFalse(result["bm25"]["accepted_record_returned"])
        self.assertFalse(result["f03"]["accepted_record_returned"])
        self.assertIsNone(result["f03"]["accepted_record_in_top3"])
        unsupported = {"answerable": False, "accepted_evidence": []}
        result = judge_baseline(self.request, unsupported, baseline, passages)
        self.assertTrue(result["f03"]["unsupported_record_returned"])
        self.assertFalse(result["bm25"]["unsupported_record_returned"])

    def test_duplicate_case_ids_rejected(self):
        with self.assertRaises(ValueError):
            unique_cases([self.request, self.request])


class SavedBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = HERE / "frozen"
        cls.passages = canonical_passages(cls.frozen)
        cls.report = json.loads((HERE / "first-results.json").read_bytes())
        cls.cases = [
            {
                "id": row["id"],
                "publisher": row["publisher"],
                "question": row["question"],
                "methods": {name: result["output"] for name, result in row["baselines"].items()},
            }
            for row in cls.report["cases"]
        ]

    def test_preserves_all_honest_methods_and_rejects_forged_citations(self):
        for req, baseline in zip(self.report["cases"], self.cases, strict=True):
            actual = judge_baseline(req, req["gold"], baseline, self.passages)
            self.assertEqual(actual, req["baselines"])
            for method, original in baseline["methods"].items():
                if original["citation"] is None:
                    continue
                for key in original["citation"]:
                    with self.subTest(case=req["id"], method=method, corrupt=key):
                        altered = copy.deepcopy(baseline)
                        citation = altered["methods"][method]["citation"]
                        citation[key] = "wrong"
                        if key == "quote":
                            # Matching hashes supplied by the same file cannot authenticate a quote.
                            citation["sha256"] = sha256(b"wrong").hexdigest()
                            if method == "f03":
                                citation["f03_evidence_sha256"] = sha256(b'"wrong"').hexdigest()
                        with self.assertRaisesRegex(ValueError, "citation record|Citation differs"):
                            judge_baseline(req, req["gold"], altered, self.passages)

    def test_standalone_scoring_rejects_a_forged_url_and_matching_saved_lookup(self):
        cases = copy.deepcopy(self.cases)
        cited = next(
            row["methods"]["f03"]["citation"]
            for row, gold in zip(cases, self.report["cases"], strict=True)
            if gold["baselines"]["f03"]["accepted_record_returned"]
        )
        cited["url"] = "https://unrelated.invalid/wrong"
        lookup = [
            {"id": p["id"], "url": p["url"], **p["provenance"]} for p in self.passages.values()
        ]
        next(r for r in lookup if r["id"] == cited["id"])["url"] = cited["url"]
        baseline = {"release_id": self.report["release_id"], "cases": cases, "records": lookup}
        predictions = {
            key: self.report[key]
            for key in ("release_id", "engine_sha256", "release_sha256", "requests_sha256")
        }
        predictions["cases"] = [
            {key: row[key] for key in ("id", "publisher", "decision")}
            for row in self.report["cases"]
        ]
        with tempfile.TemporaryDirectory() as directory:
            args = SimpleNamespace(
                frozen=self.frozen,
                baseline=Path(directory) / "baseline.json",
                predictions=Path(directory) / "predictions.json",
            )
            args.baseline.write_text(json.dumps(baseline), encoding="utf-8")
            args.predictions.write_text(json.dumps(predictions), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Citation differs"):
                score(args)

    def test_bm25_citation_must_match_the_first_indexed_candidate(self):
        req, original = next(
            (req, row)
            for req, row in zip(self.report["cases"], self.cases, strict=True)
            if row["methods"]["bm25"]["citation"]
        )
        cited = original["methods"]["bm25"]["citation"]["id"]
        other = next(record for record in self.passages if record != cited)
        for ranked in ([other, cited], [cited, cited], [cited, "unknown"], []):
            with self.subTest(ranked=ranked):
                altered = copy.deepcopy(original)
                altered["methods"]["bm25"]["ranked_ids"] = ranked
                with self.assertRaisesRegex(ValueError, "Invalid BM25 ranked records"):
                    judge_baseline(req, req["gold"], altered, self.passages)


if __name__ == "__main__":
    unittest.main()
