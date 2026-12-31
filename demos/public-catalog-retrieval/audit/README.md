# Independent evidence audit

A second implementation in Python checks the published result without importing either retrieval policy or its scorer. Run these commands from the demo directory with Python 3.11 or later.

```sh
python -B -m unittest discover -s audit -p "test_*.py"
python -B audit/independent_score.py scorecard.json
```

The auditor rejoins every published row to the frozen question and acceptable passage IDs. Each answer must carry the original complete passage, source URL and byte digest. A verbatim citation to an irrelevant passage earns zero citation credit. An answer to a question labeled unsupported also counts as a false answer. The scorecard accounts for abstentions when counting all answerable questions, and reports false answers over all unsupported questions. Citation precision uses every answered question as its denominator. An empty denominator produces an undefined rate. For BM25 the auditor recalculates recall from the unique ranked IDs, even when the answer was withheld, and includes zero-hit answerable queries. It recalculates every publisher's totals independently.

## Independent review of the transfer records

The record review and scoring review had separate inputs. The record review below checked the facts and gold passages before any held-out ranking. The execution receipt at the end checks what each method actually returned.

The reviewer read all 23 questions against the 17 source records before scoring. The 17 answerable questions each have exactly one sufficient record. The remaining six request facts absent from the indexed cards. These are agent-authored questions drawn from a declared selection. The results apply to the selected cases and these two extractive policies.

| Independently checked material | Coverage | Method |
| --- | ---: | --- |
| Treasury | 5 of 5 agencies | Joined each three-character code, name and abbreviation against both the fresh 111-entry USAspending response and the five-record selection previously committed to this repository. |
| Census | 6 of 6 state or state-equivalent codes | Matched exact FIPS, postal abbreviation, name and eight-character GNIS to the native pipe-delimited file. Independently verified each FIPS/name/postal triple in the Census Bureau's second published table. That table does not contain GNIS. |
| ECB | 6 of 6 dated rates | Selected each official series key, verified its daily frequency, quoted currency, EUR denominator, SP00 series type and A suffix, and checked the observed decimal and date against the ECB's separate full historical CSV archive. |

The Treasury questions without evidence ask about an assignment date and the office approving identifier changes. The Census cases request population at the time of code assignment and a county identifier. The ECB cases request an unselected trading date and a customer's actual spread. The date exists in the ECB historical publication. Answering it from that archive would violate the evidence boundary for this 17-record benchmark.

Six transfer questions use different dates or currencies from similar records in the same collection, and geographic and agency keys retain their different widths and namespaces. Both Treasury and Census publish federal identifiers. A match to an unqualified number or to a familiar institution name alone cannot establish the right entity or unit.

The alternate ECB download had SHA-256 `a0e2a946125860d7eb0b388d85f23b1743e652ea00f0e18d6d696726bbb32c65`. It is a continuously updated publication, so a future download can have a different archive digest. Its six compared decimal values matched all six frozen date/currency pairs. The alternate-format and registry checks corroborate representation and selection. They use the publishers' own data and cannot detect a mistake shared by all of a publisher's releases. [Treasury selection](../../agency-onboarding/data/agencies.json) · [Census ANSI table](https://www.census.gov/library/reference/code-lists/ansi/ansi-codes-for-states.html) · [ECB historical CSV archive](https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip)

## First scored run

The reader reproduced the ordinary CLI on Windows with Node 24.14.0, SQLite 3.51.2 and FTS5 by running `node evaluate.mjs --verify`. The locked threshold was 8. The Python auditor reproduced every count and rate from both methods on all 41 questions. Reversing both document and question order and executing the actual policies again produced identical citations, rankings, decisions and per-publisher totals after aligning question identities. Timings were excluded from equality checks. The first scorecard's SHA-256 was `35a4b7708b9f4d462c1da79a18ac1bc89a95f6da61b3a103de70c6835b15ec0c`. [Pre-score source and calibration](https://github.com/Frosty9810/enterprise-automation-portfolio/commit/4c54bd46ebd9975243d61624a42b8464db9c0252) · [Case rows](../scorecard.json)

| Source | Method | First supported citation / answerable | False answers / unsupported | Supported citations / all answers | Macro recall@3 |
| --- | --- | ---: | ---: | ---: | ---: |
| USGS | F03 | 0/12 | 4/6 | 0/6 | — |
| USGS | BM25 | 0/12 | 0/6 | 0/0 (undefined) | 0.5833 |
| Treasury | F03 | 0/5 | 0/2 | 0/0 (undefined) | — |
| Treasury | BM25 | 2/5 | 2/2 | 2/4 | 1 |
| Census | F03 | 2/6 | 1/2 | 2/3 | — |
| Census | BM25 | 2/6 | 0/2 | 2/2 | 1 |
| ECB | F03 | 0/6 | 0/2 | 0/0 (undefined) | — |
| ECB | BM25 | 2/6 | 0/2 | 2/2 | 1 |

On the 23 transfer questions, BM25 retrieved the gold passage somewhere in its first three on all 17 answerable cases, while its answer policy returned six correct answers. Treasury `record-06` and `record-07` reveal the main failure. Both retrieved the correct organization, yet neither record states the requested assignment date or approving office. F03's `record-15` returned the state-level Hawaii crosswalk for a county-level question. On the USGS panel F03's rate-limit answer cited the description of the catalog parameter. The shared vocabulary gave a plausible citation with no supporting fact.

All 12 synthetic scorer tests passed. Seven separate changes to in-memory copies of the first scorecard were also detected: duplicating a row without changing its total, hiding a publisher, forging citation precision, changing an original label, changing the cutoff after calibration, editing an answer quote while keeping its original digest, and adding an unknown ranked document beneath an abstention. The original scorecard remained unchanged.

**Verdict.** The frozen benchmark and source records are reproducible. The observed answers need review before use. These are bounded, deliberately selected records and agent-authored questions. Colocated questions from the same publisher share wording and source formats. The results give no general accuracy estimate for those publishers, and the held-out cases were not used to retune the first run.
