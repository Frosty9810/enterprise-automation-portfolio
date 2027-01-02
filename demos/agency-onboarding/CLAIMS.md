# Agency onboarding evidence

The committed projection of five federal agencies was retrieved from the USAspending agency reference API on **2026-12-28 at 09:48:17 UTC**. The [source manifest](data/SOURCE.json) gives the retrieval timestamp, query, field names, code list, upstream response hash and committed payload hash. Source credit goes to the U.S. Department of the Treasury, Bureau of the Fiscal Service, USAspending.gov. Reuse follows the [Treasury data policy](https://www.usaspending.gov/about?section=data-quality). The default path checks the projected payload against its recorded hash. The full upstream response is outside the committed snapshot.

| Claim | Evidence |
| --- | --- |
| The default verifier reads the named Treasury records and avoids provider access. A changed payload fails hash validation. | `test_default_registry_verification_has_no_network`, `test_registry_provenance_and_tamper_detection` |
| Refresh projects only the selected reference fields. Invalid input leaves both existing files intact. | `test_refresh_projects_only_allowed_fields_and_records_upstream_hash`, `test_invalid_refresh_preserves_both_files`. Both inject a transport result. |
| Intake preserves agency identity and refuses reassignment. Approval belongs to one booking and cannot be supplied in the intake payload. | `test_intake_idempotency_real_agency_and_conflict`, `test_review_stays_with_its_booking_and_replay_returns_same_receipt`, `test_http_requires_exact_intake_fields_and_separate_approval` |
| Holding a queued booking blocks its undelivered handoff. Completed receipts survive replay and refuse review changes. | `test_hold_blocks_queued_delivery_and_delivered_review_cannot_be_rewritten`, `test_stale_registry_blocks_progress_but_preserves_history` |
| A failed database receipt insert leaves the staged item available for retry. Competing deliveries converge on one persisted receipt. | `test_database_error_rolls_back_receipt_and_allows_retry`, `test_concurrent_delivery_replays_one_receipt` |
| The n8n workflow queues and delivers a local handoff over HTTP. A fresh process/profile replay returns the same saved receipt and direct SQL counts stay at one each. | `python n8n_smoke.py --n8n ../../demo-lab/node_modules/n8n/bin/n8n` |
| A held case causes zero outbox rows and CRM receipts in the smoke. | Separate held scenario and direct SQL verification in the same smoke command |

GitHub Actions runs PostgreSQL tests on Ubuntu and Windows and runs native n8n on Ubuntu. Agency identities are fetched public reference data. Booking labels, local review decisions and the fault trigger are test scenarios. The local database is the only handoff destination.

## Refresh policy

| Claim | Evidence |
| --- | --- |
| A Treasury refresh sends one direct request. Excessive Content-Length fails before the body is read. Unframed responses consume at most the stated bytes. | `test_redirect_consumes_only_one_loopback_request`, `test_exact_declared_byte_budget`, `test_over_budget_declared_length_skips_body`, `test_unframed_overflow_reads_at_most_budget` |
| Concurrent attempts are refused. Failed attempts share a 60-second cooldown across destination directories for the same OS account. | `test_overlapping_attempt_is_refused_before_fetch`, `test_failed_attempt_counts_across_directories_at_interval_boundary` |
| The current-data check rejects future timestamps and snapshots at or beyond 90 days. Historical replay still verifies the frozen bytes. Altered limits and a destination belonging to another source are rejected before opening the network. | `test_freshness_boundary_and_historical_replay`, `test_manifest_policy_cannot_raise_source_limits`, `test_tampered_budget_blocks_refresh_before_open`, `test_missing_policy_requires_a_separate_refresh_destination`, `test_other_source_cannot_be_overwritten_with_matching_policy` |

Run `python -m unittest discover -s tests -p test_refresh_budget.py -v` from this demo. Transport faults are synthetic. The redirect test uses a loopback server. Roll back the policy by reverting the policy commit and preserving the original matched snapshot pair.
