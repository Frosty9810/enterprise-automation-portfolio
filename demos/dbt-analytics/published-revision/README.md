# Restating a published count in dbt and DuckDB

On April 1, 2020 the Basel-Stadt health department reported 29 late laboratory notifications. The cantonal data collection revised the March 31 cumulative confirmed case count from **628 to 657**. This demo starts with the original release, applies the published correction, and checks which stored rows changed. [Publisher bulletin](https://www.bs.ch/medienmitteilungen/gd/2020-tagesbulletin-coronavirus-691-bestaetigte-faelle-im-kanton-basel-stadt) · [Source correction](https://github.com/openZH/covid_19/commit/0942c67f01f4ddb2f55ae6d8a65acd83d8b0d764)

## Reproduce it

From `demos/dbt-analytics/published-revision`, in a Python 3.12.13 virtual environment:

```sh
python -m pip install -r ../requirements.txt
python -m unittest -v test_release
python verify.py
```

The verifier reuses the billing project's pinned dbt Core, dbt-duckdb and DuckDB dependencies and profile. Each verification gets two temporary DuckDB files in `.dbt/`. All model runs read the committed data offline. Each run prints its model and test results. The final JSON receipt reports the measured changes and unchanged row counts.

## Read the result

Each daily fact is a cumulative reported count. Each weekly row holds the **last observation inside the selected March 28–31 window**. Adding daily counts would count the same earlier cases repeatedly. The corrected release also published April 1, which falls outside the window.

| Grain | Affected row | Original | Corrected | Unchanged rows |
| --- | --- | ---: | ---: | ---: |
| One canton and observation date | BS, March 31 | 628 | 657 | March 28, 29 and 30 |
| One canton and Monday-start week | BS, week of March 30, observed through March 31 | 628 | 657 | Week of March 23, observed through March 29, closing at 609 |

The [expected values](data/EXPECTED.json) were transcribed and frozen before the first model run. The [source manifest](data/SOURCE.json) identifies the complete CSV blobs, dates, license and publication references. The verifier checks each file's bytes against its pinned hash before staging it. The negative test alters a file and then its manifest to check both rejections.

## Recovery and checks

1. **Baseline.** Stage the original release. Build four daily facts and the two weekly closings, then compare every business field to the frozen baseline.
2. **Correction.** Stage the corrected release in the same database. dbt applies a merge for each model. The verifier compares the measured before/after values and changes to the frozen oracle. The affected fact and weekly row carry the new dbt invocation ID. The other three daily rows and the earlier weekly row retain their original write markers.
3. **Replay.** Rebuild against the corrected release. Every business value and stored write marker must remain identical.
4. **Stale delivery.** Stage the original release again. The older revision cannot supersede the corrected daily value, and the weekly report remains unchanged.
5. **Cold rebuild.** In an independent empty database, stage only the corrected release and build from scratch. Compare all business fields with the incremental result. The daily release number denotes the input used for that row's write, and the invocation ID identifies that dbt run. Both describe build history and are excluded from the cross-database business comparison.

Six dbt data tests run during each build. The Python checks additionally verify the measured delta, selective rematerialization, stale delivery, exact replay and cold rebuild. Markers establish which model outputs received a new invocation ID. They do not measure disk pages or storage I/O. After interruption, rerun the verifier to start a fresh isolated exercise.

**Scope and credit.** This is a portfolio reference scenario for two specific releases, one canton, one measure, and four shared observation dates. The models cover corrections to existing observations over that complete window. Credit to the Health Department of the Canton of Basel-Stadt and Open Data Basel-Stadt, distributed in the openZH cantonal collection under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The CSVs preserve the published bytes. Filtering, comparisons and weekly closings are the demo's derived work.
