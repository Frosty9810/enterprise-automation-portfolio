# LangGraph analytics evidence

The [January USGS source manifest](../usgs-postgres/SOURCE.json) gives the official query, retrieval timestamp 2026-12-27 at 23:31:30 UTC, seven records, the checksum and attribution. Credit: U.S. Geological Survey. USGS-produced data are in the U.S. public domain under the [USGS source policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits).

| Behavior | Test or command |
| --- | --- |
| The source digest matches real data and altered bytes are refused before warehouse setup. | `test_catalog_provenance_refuses_altered_bytes` |
| Direct count routes to a typed SQL tool and returns seven accepted source records. | `test_count_route_reports_seven_real_features` |
| The daily subgraph queries and fills zero days. | `test_daily_subgraph_fills_empty_days` |
| A broader request has no tool result while waiting, survives a fresh process, and produces 31 days after explicit approval. Subsequent approval refuses. | `test_pause_resumes_from_postgres_in_fresh_process` |
| Denial retains its own trace and does not affect another paused thread. | `test_denial_and_cross_thread_isolation` |
| Resume refuses changed pinned bytes and preserves the pending review. | `test_snapshot_change_refuses_resume_without_consuming_review` |
| Projection inconsistency or missing SQL table leads to an operator status. | `test_warehouse_damage_routes_to_operator`, `test_dropped_table_routes_to_operator` |
| Allowed report dates stay within the source interval. | `test_query_dates_stay_in_catalog` |

Both hosted platforms execute PostgreSQL 17, real LangGraph checkpoints and subprocess CLI commands. Warehouse damages and changed bytes are labeled test inputs. The execution scope is local and sequential. Published production examples inspired the patterns. This demo measures routing, approval and identical evidence across restart. It makes no token savings or hosted model quality claim.
