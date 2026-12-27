<!-- coderabbit-ai-generated:v1 -->

# Backend ingestion claims and validator handoff

From `demos/backend-ingestion` on Python 3.14, install `requirements.txt` and run `python -m pytest -q tests`. Every test below is in [tests/test_ingestion.py](tests/test_ingestion.py). The dedicated workflow runs this same nested suite on Ubuntu and Windows.

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:99b867c3e9465a851e8a8f5ca296e1501e7f80ee196948b0814c7030abad66e2 -->

| Claim | Exact test |
| --- | --- |
| Provider schemas reject wrong types (including bool, string and float amounts), bounds, missing or extra fields, invalid kind, lifecycle, currency and IDs without writes | `test_strict_intake_rejects_invalid_payloads` |
| Reordered payload replays with the original receipt; changed valid payload conflicts without writes; same event ID can be used in another tenant/provider | `test_replay_conflict_and_tenant_provider_namespaces` |
| SQL sums by currency, kind and provider and scopes rows to the tenant | `test_sql_summary_separates_tenant_provider_currency_and_kind` |
| Two simultaneous writers using separate SQLite connections converge on one receipt, one effect and one audit row | `test_concurrent_deliveries_use_separate_connections` |
| CRM pagination, normalized lifecycle, durable reports and tenant lookup isolation | `test_import_pages_and_report_survive_reopening` |
| HTTP 429 honors zero and one second exactly, with computed fallback for malformed headers and HTTP dates | `test_429_recovers_with_retry_after_or_fallback` |
| An ASCII delay above one second stops without sleep or an additional request, persists the reason, and preserves prior page commits | `test_retry_after_over_cap_stops_without_retry` |
| HTTP 429 and timeout exhaust the retry budget with durable attempt evidence | `test_retry_exhaustion_persists_attempts_without_effect` |
| Permanent HTTP failures, invalid JSON or content encoding, invalid next cursor and invalid event contracts do not retry | `test_permanent_provider_errors_do_not_retry` |
| Repeated cursor persists a partial report and preserves earlier committed effects; page cap bounds reads | `test_repeated_cursor_saves_partial_run_and_prior_commit`, `test_paging_stops_at_its_cap` |
| Import reports persist event schema failures and terminal status; malformed pages count zero, valid siblings are withheld, and earlier effects survive. Independent SQL and a fresh CLI process verify the saved report | `test_rejection_counts_persist_without_applying_invalid_pages` |
| Migrating an original schema preserves ledger data and reports unknown historical counts as null on repeated opens | `test_original_schema_migrates_once_and_preserves_unknown_counts` |
| Import reports separately count new events, replays, and conflicts | `test_import_counts_replay_and_conflict_without_mutating_effects` |
| Independent SQL trigger aborts a late counter write; receipt, effect, audit and counter all roll back, then a clean retry works | `test_sql_trigger_rolls_back_event_and_run_counter` |
| Two real CLI processes reuse the same SQLite receipt with reordered input; fixture CLI import then counts the replay | `test_real_cli_restart_persists_reordered_receipt` |
| Real Uvicorn subprocess accepts TCP HTTP on loopback, replays an event, imports fixture pages and serves a tenant-scoped report | `test_real_uvicorn_loopback_http` |

<!-- /coderabbit-ai-generated:v1 -->

The route tests use in-process ASGI requests. Provider reads always use authored HTTPX mock responses, including when the entry point is real local HTTP. The suite does not validate a third-party provider, real provider timing, authenticated tenant isolation, or hosted deployment.

For a manual pass, use the commands in [README.md](README.md) with a new SQLite file. Compare the receipt IDs from the two CLI processes, verify the import counters, then look up the same run under a different tenant label. From the repo root, check lint and format with `ruff check demos/backend-ingestion` and `ruff format --check demos/backend-ingestion` using the repository config. Run the existing governor from `demo-lab` as a separate portfolio regression gate; the dedicated workflow exercises the new Python suite.
