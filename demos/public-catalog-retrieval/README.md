# Can a support desk answer from the public record?

An operator asks when the Department of Energy received agency code `089`. The Treasury directory confirms the code and abbreviation. It gives no assignment date. In this exercise BM25 returned that authentic record as an answer. The corpus, original decisions and independent scoring are available below so another engineer can inspect the failure.

## What was measured

The first panel contains 18 USGS glossary and API passages. The second contains 17 real records from three other publishers. Its five Treasury agencies, six Census states or equivalents and six dated ECB rates share one search index. Separate PostgreSQL tables preserve each publisher's native identifiers, units and dates. Agency codes and geographic codes retain leading zeros. ECB rates are quoted units of the selected currency per euro. An independent reviewer checked every selected record. [Source manifest](SOURCE.json) · [Selection and source limits](inputs/records/README.md) · [Independent checks](audit/README.md)

Both methods saw the same passages within each panel. F03 uses the existing support desk with one lowercase title as the topic. SQLite FTS5/BM25 searches titles and full text. The six USGS development questions selected an inclusive BM25 relevance cutoff of 8. The cutoff, implementation and scoring rules were committed before either evaluation panel ran. Evaluation used 18 USGS questions and 23 transfer questions, including six unsupported questions per panel. Every answer had to cite an exact passage. All cases were agent-authored. [Input freeze](https://github.com/Frosty9810/enterprise-automation-portfolio/commit/6e26d52bac517cb7884409f5a22168349b68ee16) · [Transfer freeze](https://github.com/Frosty9810/enterprise-automation-portfolio/commit/99c5d31185872350f2785eeaf68a6fe46966359e) · [Method and cutoff freeze](https://github.com/Frosty9810/enterprise-automation-portfolio/commit/4c54bd46ebd9975243d61624a42b8464db9c0252)

| Evaluation panel | Method | First citation supported / answerable | False answers / unsupported | Supported citations / all answers |
| --- | --- | ---: | ---: | ---: |
| USGS definitions | F03 | 0/12 | 4/6 | 0/6 |
| USGS definitions | BM25 | 0/12 | 0/6 | Undefined (0 answers) |
| Three-publisher records | F03 | 2/17 | 1/6 | 2/3 |
| Three-publisher records | BM25 | 6/17 | 2/6 | 6/8 |

BM25's raw top three contained acceptable evidence for all 17 answerable transfer questions. On USGS its macro recall at three was 7/12. The June 30 yen question illustrates why the candidate list deserves inspection. The correct dated rate ranked second and the method abstained. Both false transfer answers concerned Treasury agencies whose identities were correct but whose records lacked the requested fact. A reviewer should confirm the requested field, entity, date and unit before using a candidate. These results support a human-reviewed search demonstration. [First scorecard, including every miss and publisher breakdown](scorecard.json) · [Per-query timings from one Windows run](first-run-timings.json)

## Reproduce the evidence

From this directory, use Node.js 24.14.0 with SQLite FTS5, Python 3.11 or later and PostgreSQL 17 client and server binaries. Set `PGBIN` to their directory if needed. On Linux, run the database drill as an ordinary user. The default commands read the committed inputs offline.

```sh
python -B inputs/usgs/verify.py
python -B inputs/records/verify.py
node --test provenance.test.mjs evaluation.test.mjs ../../demo-lab/support-evaluation.test.mjs ../../demo-lab/support-intent-policy.test.mjs
node evaluate.mjs --fit
node evaluate.mjs --verify
python -B -m unittest -v test_capture
python -B -m unittest discover -s audit -p "test_*.py"
python -B audit/independent_score.py scorecard.json
python -B record_restore.py
```

`--verify` scores both panels again, reverses input order and compares case decisions and totals with the first-run scorecard. Timings are excluded from the equality check. The independent Python audit recomputes metrics from individual decisions and the frozen labels. Retrievers work locally and make zero model calls. To compare future source publications, use the explicit refresh commands in the [USGS handoff](inputs/usgs/README.md) and [record handoff](inputs/records/README.md).

To inspect the frozen evidence with SQL, run `python -B -m unittest -v test_capture.FrozenSqlExamples`. It executes the queries printed in seven Python module docstrings against the committed artifacts, including Treasury identifiers with leading zeros and the count of unsupported questions each method answered.

## What a restore has to preserve

The database drill loads native source rows, dumps PostgreSQL, stops the source, restores into an empty cluster and compares each field with independent row expectations. It checks column types, nullability, primary keys and five publisher-specific check constraints. Eight rolled-back invalid writes exercise code formats, the euro base and finite positive rates. Four deliberate value edits keep all three row counts unchanged. A second fresh cluster retries the good archive. Removing the Treasury code rule, weakening the ECB currency rule under its original name, or dropping the composite ECB key all leave the 17 values intact. Each change fails verification. The JSON receipt identifies each fault. The sample exercises selected edge cases. Performance under load, off-site archive recovery and production failover require separate measurements. [Native row expectations](inputs/records/expected-rows.json) · [Operating procedure for disposable clusters](../postgres-restore/README.md)

## Ownership and scope

The [requested-field review experiment](field_review/README.md) tests the next question raised by the original results. If an analyst explicitly selects the fact, period and unit, can the indexed record support a reviewable proposal on a fresh 24-case release?

The public agencies publish the underlying material. This AI-assisted portfolio reference implements the evaluation, the database drill and the repeatable checks. A separate agent reviewed the labels and used a separate scoring implementation. This small, purposively selected set supports a discussion of failure diagnosis in an interview. It supplies no estimate of customer support accuracy on live traffic. Any change to retrieval, thresholds or release rules needs a new held-out panel to measure improvement. [Claim ledger](CLAIMS.md)
