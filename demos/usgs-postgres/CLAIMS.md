<!-- coderabbit-ai-generated:v1 -->

# Claims and verification

Source: the [USGS Earthquake Catalog](https://earthquake.usgs.gov/fdsnws/event/1/), fetched **2026-12-27 at 23:31:30 UTC**. See [SOURCE.json](SOURCE.json) for exact query, timestamp, raw SHA-256 and measured seven-feature count. **Credit: U.S. Geological Survey.** USGS-produced data are U.S. public domain under the [USGS copyright and credits policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits).

## Evidence map

All test names are from [tests/test_pipeline.py](tests/test_pipeline.py). Run `python -m pytest -q -ra` against real PostgreSQL 17. A missing database fails the integration tests.

| Claim | Test or command |
| --- | --- |
| The saved source verifies and projects the seven observed IDs. | `test_provenance_hash_count_projection_schema`, `test_real_seed_reconciles_sql` |
| A tampered pair, bad envelope, duplicate JSON key, or repeated ID leaves populated tables unchanged. | `test_tampered_snapshot_changes_no_tables`, `test_invalid_envelope_changes_no_tables`, `test_duplicate_ids_fail_before_writes` |
| The receipt survives a fresh process and exact replay adds no rows. | `test_exact_replay_immutable`, `test_fresh_process_inspection_and_replay`; `python pipeline.py` twice and `python pipeline.py --inspect SHA` |
| Key order, equivalent decimal representations and ignored fields do not change the projection identity. | `test_canonical_key_order_equivalent_decimals_and_negative_zero`, `test_duplicate_projection_and_subset_absence` |
| Nulls stay SQL NULL; invalid timestamp and measurement values are quarantined. | `test_nullable_fields_are_null_not_zero`, `test_invalid_timestamp_and_nonfinite_measurements_quarantine` |
| Revision is strictly ordered independently of occurrence time; omitted rows survive. | `test_newer_revision_updates_even_with_earlier_occurrence`, `test_older_revision_stale_even_with_later_occurrence`, `test_duplicate_projection_and_subset_absence` |
| Old receipts and quarantine persist after correction; every record counts once. | `test_same_revision_conflict_old_receipt_and_quarantine_immutable`, `test_malformed_row_then_corrected_new_batch_inserts`, `test_mixed_outcomes_conserve_and_match_sql` |
| SQL failure rolls back accepted changes and receipt writes; clean retry succeeds. | `test_transaction_rollback_then_retry` |
| Default seed never calls the provider; explicit refresh keeps exact bytes on success and preserves prior files on network, parse, size, or truncation failure. | `test_default_seed_forbids_network`, `test_mock_refresh_success_preserves_exact_source_bytes`, `test_mock_refresh_failure_preserves_files` |

## Execution boundaries

Ubuntu 26.04.1, Python 3.14.4, real PostgreSQL **17.12** from the pinned Debian image: **29 passed, 0 failed, 0 skipped**. Ruff lint and format passed. The CLI seed/replay/inspect report matched across separate processes. An explicit refresh to a temporary directory fetched a real response; the bundled extract retains its original retrieval date and bytes.

The automated suite is snapshot only. Tests that change source records create temporary **fault injection** cases; they are not USGS revisions or extra observations. The refresh tests use mock transport. Database tests execute real SQL; the rollback test uses a temporary SQL constraint. Windows uses the hosted PostgreSQL 17 binaries and reports the actual version and counts in CI; no Windows result is claimed for this local run.
