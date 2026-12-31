"""Regression tests for the independent score auditor.

Check that every recorded case identity occurs once within its own panel.

>>> query("scorecard.json",
...       "SELECT panel.key, count(*), count(DISTINCT item.value ->> '$.id') "
...       "FROM json_each(?, '$.panels') AS panel, json_each(panel.value, '$.cases') AS item "
...       "GROUP BY panel.key ORDER BY panel.key")
[('records', 23, 23), ('usgs', 18, 18)]
"""

import json
import unittest
from copy import deepcopy

from independent_score import digest, score


def example():
    passages = {}
    for name in "abc":
        text = f"Synthetic passage {name}"
        passages[name] = {
            "id": name,
            "text": text,
            "sha256": digest(text.encode()),
            "url": f"https://example.org/#{name}",
        }
    labels, rows = [], []
    for index, (gold, answer, ranks) in enumerate(
        [
            (["a", "b"], "b", ["b"]),
            (["c"], None, []),
            ([], "b", ["b"]),
            ([], None, ["a"]),
            (["c"], "a", ["a", "c"]),
        ]
    ):
        label = {
            "id": str(index),
            "question": f"synthetic {index}",
            "answerable": bool(gold),
            "gold_ids": gold,
        }
        labels.append(label)
        citation = None
        if answer:
            source = passages[answer]
            citation = {
                "id": answer,
                "quote": source["text"],
                "sha256": source["sha256"],
                "url": source["url"],
                "f03_evidence_sha256": digest(json.dumps(source["text"]).encode()),
            }
        result = {"status": "answer" if answer else "abstain", "citation": citation}
        rows.append(
            {
                **deepcopy(label),
                "methods": {
                    "f03": {**deepcopy(result), "ranked_ids": None},
                    "bm25": {**deepcopy(result), "ranked_ids": ranks},
                },
            }
        )
    return {"passages": list(passages.values())}, labels, {"cases": rows}


class ScoreAudit(unittest.TestCase):
    def setUp(self):
        self.corpus, self.labels, self.result = example()

    def audit(self):
        return score(self.corpus, self.labels, self.result)

    def test_independent_hand_calculation(self):
        expected = {
            "answerable": 3,
            "unsupported": 2,
            "answers": 3,
            "top1_hits": 1,
            "false_answers": 1,
            "supported_citations": 1,
        }
        actual = self.audit()
        self.assertEqual(actual["f03"], expected)
        self.assertEqual(actual["bm25"], {**expected, "macro_recall_at_3": 0.5})

    def test_all_abstain(self):
        for row in self.result["cases"]:
            for method in row["methods"].values():
                method.update(status="abstain", citation=None)
        actual = self.audit()["bm25"]
        self.assertEqual(
            (actual["answers"], actual["supported_citations"], actual["false_answers"]), (0, 0, 0)
        )
        self.assertEqual(actual["macro_recall_at_3"], 0.5)

    def test_duplicate_row_fails_even_with_standard_number_of_rows(self):
        self.result["cases"][2] = self.result["cases"][0]
        with self.assertRaisesRegex(ValueError, "duplicate scored case"):
            self.audit()

    def test_empty_result_fails(self):
        self.result["cases"] = []
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            self.audit()

    def test_case_label_swapped_for_answer_fails(self):
        self.result["cases"][4]["gold_ids"] = ["a"]
        with self.assertRaisesRegex(ValueError, "altered label"):
            self.audit()

    def test_edited_quote_with_frozen_hash_fails(self):
        for method in ("f03", "bm25"):
            with self.subTest(method=method):
                corpus, labels, result = example()
                result["cases"][0]["methods"][method]["citation"]["quote"] += "."
                with self.assertRaisesRegex(ValueError, "changed citation text"):
                    score(corpus, labels, result)

    def test_changed_source_with_stale_citation_fails(self):
        self.corpus["passages"][1]["text"] += "."
        self.corpus["passages"][1]["sha256"] = digest(self.corpus["passages"][1]["text"].encode())
        with self.assertRaisesRegex(ValueError, "changed citation text"):
            self.audit()

    def test_borrowed_link_fails(self):
        for method in ("f03", "bm25"):
            with self.subTest(method=method):
                corpus, labels, result = example()
                result["cases"][0]["methods"][method]["citation"]["url"] = "https://example.org/#c"
                with self.assertRaisesRegex(ValueError, "changed citation URL"):
                    score(corpus, labels, result)

    def test_duplicate_top_three_cannot_inflate_recall(self):
        self.result["cases"][0]["methods"]["bm25"]["ranked_ids"] = ["b", "b"]
        with self.assertRaisesRegex(ValueError, "invalid top three"):
            self.audit()

    def test_unknown_rank_cannot_hide_under_abstention(self):
        self.result["cases"][3]["methods"]["bm25"]["ranked_ids"] = ["withheld"]
        with self.assertRaisesRegex(ValueError, "unknown ranked ID"):
            self.audit()

    def test_empty_answerable_denominator(self):
        self.labels = self.labels[2:4]
        self.result["cases"] = self.result["cases"][2:4]
        self.assertIsNone(self.audit()["bm25"]["macro_recall_at_3"])

    def test_input_order_does_not_change_score(self):
        old = self.audit()
        self.result["cases"].reverse()
        self.corpus["passages"].reverse()
        self.labels.reverse()
        self.assertEqual(self.audit(), old)


if __name__ == "__main__":
    unittest.main()
