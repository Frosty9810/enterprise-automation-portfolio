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

## Event-time and backfill extension

The [February response and manifest](february/SOURCE.json) identify the USGS Earthquake Catalog query retrieved **2026-12-28 at 09:26:16 UTC**, three features, raw SHA-256 and license. Credit: U.S. Geological Survey. USGS-produced data are U.S. public domain under the [USGS credit and copyright policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits). January's original bytes remain unchanged. This section uses the same hosted Ubuntu and Windows PostgreSQL suite.

| Claim | Evidence |
| --- | --- |
| Preview verifies the original February snapshot without SQL or provider access. | `test_february_preview_validates_real_snapshot_without_database_or_provider` |
| A late January backfill adds seven stored events after the three February records. Exact batch replay preserves both receipts and tables. | `test_cli_applies_late_january_after_february_and_replays` |
| Applying a batch with the wrong query or an occurrence on the exclusive end leaves populated tables unchanged. | `test_backfill_rejects_wrong_manifest_and_utc_end_before_writes` |
| A newer revision can move one event between UTC days and preserve the previous receipts. Null magnitude leaves the event counted but unmeasured. The correction is fault injection. | `test_report_moves_a_corrected_event_and_preserves_original_receipts` |
| UTC grouping handles the day before the epoch and fills an empty day with zero. | `test_report_groups_negative_epoch_by_utc_floor` |
| Explicit February refresh requests the February URL and rejects an out-of-window payload before replacing files. This test uses mock transport. | `test_refresh_checks_source_window_before_replacing_pair` |
| Overlong report windows fail before opening PostgreSQL. | `test_report_limits_window_before_opening_database` |


## Historical significance projection

| Observable claim | Reproduction |
| --- | --- |
| Upgrading both previously receipted monthly batches preserves v1 events, immutable receipts and the daily report. | `test_upgrade_preserves_existing_v1_receipts_events_and_report` |
| After the seven-row January checkpoint the incomplete report is refused. Separate processes finish February and return the same ordered ten observations as a clean PostgreSQL build, the raw source features and SQLite's independent JSON query. | `test_checkpoint_resume_across_processes_matches_clean_rebuild` |
| A failure at February's checkpoint rolls back all three February rows and preserves January. The operator can retry. | `test_failed_second_checkpoint_rolls_back_only_second_batch` |
| A missing snapshot, a substituted batch with its own valid manifest, or an unsupported stored contract causes no additional writes. | `test_persisted_plan_rejects_changed_source_or_unknown_contract` |
| Completed repeats return the same two checkpoints and report. Both v1 receipts must already exist. | `test_completed_resume_and_report_are_idempotent`, `test_requires_both_v1_receipts` |
| Missing or null significance remains unknown. Zero is a distinct integer. Malformed scores identify the batch and record in the error. | `test_significance_contract_keeps_unknown_distinct_from_zero` |

| Refresh policy claim | Verification |
| --- | --- |
| The live transport makes a single request, refuses declared oversize bodies before reading and reads no more than 1,000,000 bytes with unknown length. | `test_download_byte_ceiling` |
| Simultaneous and failed refreshes consume a persistent, per-user/per-query minute interval across output directories. A second writer cannot overlap publication to the same directory. | `test_budget_follows_query_across_destinations`, `test_slow_refresh_holds_destination_lock_after_interval`, `test_simultaneous_refreshes_make_one_request`, `test_failed_attempt_consumes_budget_until_inclusive_interval` |
| A capture is fresh before the 90-day boundary. The refresh refuses stale and future-dated captures and preserves the prior pair. | `test_freshness_boundary_preserves_previous_pair` |
| An existing manifest with an altered or missing policy fails before transport or current-data use. Legacy archives still replay for both months. | `test_modified_manifest_budget_refused_before_request`, `test_legacy_window_only_allows_historical_replay` |

Revert the policy commit to roll back. The frozen GeoJSON bytes are unchanged.
