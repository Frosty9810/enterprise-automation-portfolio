import unittest

from preview import AGENCIES, ROOT, decode, index_export, load_registry, preview


class AccountPreviewTests(unittest.TestCase):
    def setUp(self):
        self.registry, self.digest = load_registry(AGENCIES / "data")
        self.baseline = decode((ROOT / "baseline.json").read_bytes())
        self.current = decode((ROOT / "current.json").read_bytes())

    def report(self):
        return preview(self.registry, self.digest, self.baseline, self.current)

    def test_fixture_decisions_and_source_receipt(self):
        report = self.report()
        self.assertEqual(report["source_sha256"], self.digest)
        self.assertEqual(
            [(row["external_id"], row["decision"]) for row in report["accounts"]],
            [
                ("012", "matched"),
                ("068", "propose_rename"),
                ("069", "review_conflict"),
                ("089", "propose_create"),
                ("097", "review_conflict"),
            ],
        )

    def test_new_crm_record_with_different_name_requires_review(self):
        self.current.append({"Agency_Code__c": "089", "Name": "New local record"})
        self.assertEqual(self.report()["accounts"][3]["decision"], "review_conflict")

    def test_independent_convergence_is_matched(self):
        self.current[2]["Name"] = self.registry["069"]["agency_name"]
        self.assertEqual(self.report()["accounts"][2]["decision"], "matched")

    def test_crm_owned_fields_and_order_do_not_affect_report(self):
        before = self.report()
        self.current.reverse()
        self.current[0]["Description"] = "private operator note"
        self.assertEqual(before, self.report())
        self.assertNotIn("private operator note", str(self.report()))

    def test_malformed_and_ambiguous_exports_rejected(self):
        for rows in (
            {},
            [None],
            self.current * 2,
            [{"Agency_Code__c": 12, "Name": "Bad key"}],
            [{"Agency_Code__c": "999", "Name": "Unknown"}],
            [{"Agency_Code__c": "012", "Name": "   "}],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                index_export(rows, self.registry)
