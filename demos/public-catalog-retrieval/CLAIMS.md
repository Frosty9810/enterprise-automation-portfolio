# Claims a reviewer can reproduce

| Claim | Evidence and command |
| --- | --- |
| The 18 USGS passages come from two captured official pages. The 17 other records come from Treasury, Census and the ECB. | `python -B inputs/usgs/verify.py`, `python -B inputs/records/verify.py`, and `node --test provenance.test.mjs`. [Retrieval dates, licenses, attribution and source manifests](SOURCE.json) |
| The cutoff was selected on six development questions. The case lists, source inputs and rule were frozen before the first real score. | `node evaluate.mjs --fit`. Compare [protocol](protocol.json), [development trials](calibration.json), and the linked freeze commits in the [walkthrough](README.md). |
| A genuine citation can fail to answer the question. BM25 made two such errors on the six unsupported transfer cases. | `node evaluate.mjs --verify` and `python -B audit/independent_score.py scorecard.json`. Inspect `record-06` and `record-07` in [the first scorecard](scorecard.json). |
| The raw BM25 top three contained the gold evidence for all 17 answerable transfer cases. The accepted first answer was supported in six. | Compare each record's ordered candidate IDs, the decision and its gold IDs in the same scorecard. The independent verifier recomputes both denominators. |
| One dump and two fresh restores reproduce all 17 native rows. Four changed fields fail despite equal counts, and removal of the composite key fails despite identical rows. | `python -B record_restore.py`. Inspect `deliberate_edits_detected`, `retry_rows_by_publisher` and `schema_fault_detected`. |
| A restored database rejects invalid future writes. Weakening a rule can break that property with every published row still correct. | `python -B record_restore.py` exercises eight invalid writes and checks the two deliberately altered publisher rules against the native 17-row expectations. |
| Altered evidence, mislabeled decisions and false totals can be detected independently. | `python -B -m unittest discover -s audit -p "test_*.py"`. [Audit methods and limits](audit/README.md) |
| Seven runnable SQLite queries let a reviewer inspect the source manifests, records and scored decisions. | `python -B -m unittest -v test_capture.FrozenSqlExamples` executes each example against the frozen files and checks its rows. |
