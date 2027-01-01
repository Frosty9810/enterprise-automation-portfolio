# Can this record support the requested fact?

An analyst looking up a public record needs to know whether it establishes the requested value for the right entity, period and unit. A correct search result can still omit the requested field. In the [original benchmark](../README.md), 17 of 17 answerable transfer requests had a relevant record among the first three results. Only six received a supported first answer, and two of six unsupported requests received an answer.

This experiment compares the original text-only F03 and SQLite BM25 methods with a local field lookup. The analyst selects the field, unit and identifying context for the lookup. The baseline methods receive the question text alone. These are different operator workflows. A successful field lookup produces a proposal for a human reviewer. This command has no approval, publication or downstream write operation.

## Which records were available?

| Source population | Indexed selection | What is outside the selection |
| --- | --- | --- |
| World Bank economy directory | Three deliberately chosen economy records, Bolivia, Japan and Kenya, observed on 31 December 2026 | Other economies, historical classifications, the date of an individual classification and numeric income series |
| NOAA CO-OPS monthly water levels | Monthly rows for January and February 2024 at Honolulu and Key West, measured relative to the local station datum | Other stations, other datums and intramonth timing. Both captured responses contain March rows that are outside the frozen index. |
| U.S. Census Bureau state crosswalk | Four fresh state IDs for Arkansas, Florida, New Mexico and Texas from the same crosswalk publisher used in the first benchmark | Cities, historical crosswalk revisions and most states. Leading zeros are part of an identifier. |

The [frozen release](frozen/README.md) credits each publisher and provides the URLs and record selection. Six original files yield eleven eligible indexed records. Each publisher contributes four supported and four unsupported questions. Two Codex reviewers independently authored and checked the labels before the new policy ran. The checksum-list digest was [posted before implementation](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/112#issuecomment-8267633462). Reproducing the sources and reusing their labels are separate steps.

## Acceptance criteria

Before scoring, the required minimum was nine exact proposals on twelve supported requests, zero proposals on twelve unsupported requests and all three fault controls passing. Preserve the first results on every case, including all misses, even if the threshold fails. The cohort is deliberately balanced. An accuracy rate for production traffic and an estimate of time saved both require a separate operator study.

## First run on the 24 held-out requests

| Publisher | Fully cited proposals / supported | Proposals / unsupported | F03 accepted record / unsupported citation | BM25 accepted record / unsupported citation |
| --- | ---: | ---: | ---: | ---: |
| World Bank | 4/4 | 0/4 | 4 / 4 | 0 / 0 |
| NOAA | 4/4 | 0/4 | 0 / 0 | 0 / 0 |
| Census | 4/4 | 0/4 | 2 / 3 | 1 / 1 |
| **Total** | **12/12** | **0/12** | **6 / 7** | **1 / 1** |

BM25 ranked an accepted record among its first three for all twelve supported questions. Only two citations reached its original display threshold of 8, including one on an unsupported question. F03 emitted thirteen citations. Neither text-only method extracts a field value. The structured method had no incorrect proposals or missed supported requests on this small panel. A synthetic field swap, wrong observation date and withheld source all blocked a proposal. The predeclared experimental threshold passed. Representative traffic, analyst time and an operator-accepted field pilot remain unmeasured. [All 24 decisions and original baseline misses](first-results.json) · [Independent label review](label-review.md) · [Code frozen before scoring](https://github.com/Frosty9810/enterprise-automation-portfolio/commit/1e132f4a7ca7d34a5b2a51ca11dc3faf608b5221)

Seven unsupported requests selected a real indexed record but lacked the requested field evidence. A wrong datum and an out-of-index period both produced the generic reason “Expected one eligible indexed record, found 0”. The correct decision to withhold does not establish how quickly an analyst could diagnose the cause.

## Run it locally

Use Python 3.11+ and Node 24.14.0 from this directory. Run the `--help` command to see the shape of the operator request. For an ordinary lookup, save this JSON as `request.json`.

```json
{"publisher":"worldbank","operator":{"requested_field":"capitalCity","requested_unit":null,"context":{"economy_id":"JPN"}}}
```

```sh
python -B engine.py --help
python -B engine.py --release frozen/release.json --request request.json
python -B frozen/check_labels.py
python -B -m unittest discover -v -p 'test_*.py'
node --test baselines.test.mjs
python -B replay.py
```

The example produces `Tokyo`, with the native pointer `/1/0/capitalCity`, record `wb.JPN` and `proposal_pending_review`. Inspect the emitted native source, original units, context and pointer before using any value. A `review` disposition carries the reason the request could not be grounded. Keep the manual lookup route available.

### Replaying the original code and the maintained version

The first score used the byte-exact [method pins](method-pins.json). Repository-wide CI subsequently caught Python import ordering, formatting and a broad-exception lint finding. The scorer deliberately records a raised error as a failed case so it stays in the denominator. The four original Python source and test files are preserved as [archived source text](first-python-sources.json). Replay verifies every original hash before running those files in a disposable directory, then reproduces the original score byte for byte. It runs the maintained CLI and scorer separately and compares every substantive decision, citation, baseline and aggregate. The two allowed differences identify the engine bytes and the prediction file that actually ran.

### Inspect the frozen evidence with SQL

From this directory, run `python -B -m unittest -v test_sql_examples` to execute the SQLite examples in the maintained modules. The engine example counts the records and original files available to each publisher. The scoring examples inspect the saved first-run decisions.

The [original label checker](frozen/check_labels.py) is preserved at the digest in the [first release](frozen/SHA256SUMS). Its [companion SQLite example](test_sql_examples.py) runs in the same test command. It groups the archived labels by answerability and checks that all 12 supported labels name a native pointer and all 12 unsupported labels describe the missing fact. Run `python -B frozen/check_labels.py` to resolve the accepted values against the native bytes.
