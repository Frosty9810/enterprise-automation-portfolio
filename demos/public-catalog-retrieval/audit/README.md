# Independent evidence audit

A second implementation in Python checks the published result without importing either retrieval policy or its scorer. Run these commands from the demo directory with Python 3.11 or later.

```sh
python -B -m unittest discover -s audit -p "test_*.py"
python -B audit/independent_score.py scorecard.json
```

The auditor rejoins every published row to the frozen question and acceptable passage IDs. Each answer must carry the original complete passage, source URL and byte digest. A verbatim citation to an irrelevant passage earns zero citation credit. An answer to a question labeled unsupported also counts as a false answer. The scorecard accounts for abstentions when counting all answerable questions, and reports false answers over all unsupported questions. Citation precision uses every answered question as its denominator. An empty denominator produces an undefined rate. For BM25 the auditor recalculates recall from the unique ranked IDs, even when the answer was withheld, and includes zero-hit answerable queries. It recalculates every publisher's totals independently.

## Independent review of the transfer records

The reviewer read all 23 questions against the 17 source records before scoring. The 17 answerable questions each have exactly one sufficient record. The remaining six request facts absent from the indexed cards. These are agent-authored questions drawn from a declared selection. The results apply to the selected cases and these two extractive policies.

| Independently checked material | Coverage | Method |
| --- | ---: | --- |
| Treasury | 5 of 5 agencies | Joined each three-character code, name and abbreviation against both the fresh 111-entry USAspending response and the five-record selection previously committed to this repository. |
| Census | 6 of 6 state or state-equivalent codes | Matched exact FIPS, postal abbreviation, name and eight-character GNIS to the native pipe-delimited file. Independently verified each FIPS/name/postal triple in the Census Bureau's second published table. That table does not contain GNIS. |
| ECB | 6 of 6 dated rates | Selected each official series key, verified its daily frequency, quoted currency, EUR denominator, SP00 series type and A suffix, and checked the observed decimal and date against the ECB's separate full historical CSV archive. |

The Treasury questions without evidence ask about an assignment date and the office approving identifier changes. The Census cases request population at the time of code assignment and a county identifier. The ECB cases request an unselected trading date and a customer's actual spread. The date exists in the ECB historical publication. Answering it from that archive would violate the evidence boundary for this 17-record benchmark.

Six transfer questions use different dates or currencies from similar records in the same collection, and geographic and agency keys retain their different widths and namespaces. Both Treasury and Census publish federal identifiers. A match to an unqualified number or to a familiar institution name alone cannot establish the right entity or unit.

The alternate ECB download had SHA-256 `a0e2a946125860d7eb0b388d85f23b1743e652ea00f0e18d6d696726bbb32c65`. It is a continuously updated publication, so a future download can have a different archive digest. Its six compared decimal values matched all six frozen date/currency pairs. The alternate-format and registry checks corroborate representation and selection. They use the publishers' own data and cannot detect a mistake shared by all of a publisher's releases. [Treasury selection](../../agency-onboarding/data/agencies.json) · [Census ANSI table](https://www.census.gov/library/reference/code-lists/ansi/ansi-codes-for-states.html) · [ECB historical CSV archive](https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip)
