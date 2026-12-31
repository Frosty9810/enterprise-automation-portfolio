<!-- coderabbit-ai-generated:v1 -->

# Data engineering and BI lab

Load synthetic billing and CRM events into a local dimensional warehouse. A later batch revises January 2 even though January 3 is already in the warehouse. Replay the later batch to see that it contributes no additional facts.

This lab is separate from the [CRM backfill drill](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/60), the [billing recovery workflow](../../demo-lab/billing/README.md), and the [GraphQL](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/71) and [standalone stack](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) follow-ups.

## Setup

Use Python 3.12 and Java 17 or 21 (tested with Java 21). Set `JAVA_HOME` to your Java installation. Setup downloads dependencies; the runs use local files and require no accounts or credentials. See the [PySpark installation guide](https://spark.apache.org/docs/4.0.1/api/python/getting_started/install.html) and [Airflow installation guide](https://airflow.apache.org/docs/apache-airflow/2.11.0/start.html).

```bash
cd demos/data-engineering
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-airflow.txt \
  --constraint https://raw.githubusercontent.com/apache/airflow/constraints-2.11.0/constraints-3.12.txt
python -m pip install -r requirements.txt
```

Install Spark separately so Airflow's constraints for optional provider dependencies do not select an older PySpark. For the standalone CLI, only `requirements.txt` is needed.

## Run with Airflow

Run from the lab directory. These commands run actual DAG tasks against a local Airflow metadata database without starting a scheduler or webserver.

```bash
export AIRFLOW_HOME="$PWD/.runtime/airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export DATA_ENGINEERING_RUN_DIR="$PWD/.runtime/airflow-run"
airflow db migrate
airflow dags test billing_crm_local 2025-01-01T00:00:00+00:00 --conf '{"batch":"first"}'
airflow dags test billing_crm_local 2025-01-02T00:00:00+00:00 --conf '{"batch":"late"}'
airflow dags test billing_crm_local 2025-01-03T00:00:00+00:00 --conf '{"batch":"late"}'
```

The DAG loads a named fixture, then publishes `daily_account_metrics.csv` next to `warehouse.sqlite` in the run directory. Airflow run dates label executions; they do not filter input events. Use a fresh run directory to repeat the experiment from an empty warehouse.

## Run the same SQL pipeline directly

```bash
for batch in first late late; do
  python pipeline.py "fixtures/$batch.jsonl" .runtime/cli/warehouse.sqlite \
    .runtime/cli/daily_account_metrics.csv
  cat .runtime/cli/daily_account_metrics.csv
done
python -m unittest -v test_data_engineering
```

| Load | Inserted | Replayed | Jan 2 paid invoices | Jan 2 paid cents | Jan 2 lead creations / qualifications |
| --- | ---: | ---: | ---: | ---: | ---: |
| First | 3 | 0 | 1 | 1200 | 1 / 0 |
| Late | 2 | 0 | 2 | 2000 | 1 / 1 |
| Replay late | 0 | 2 | 2 | 2000 | 1 / 1 |

## Contracts and BI export

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:0c997318b09db591f881d59b8ac86623df3a3ac3f668433a575b4a0f64a5edd3 -->

- Each JSONL record has `source`, `event_id`, `account_id`, `occurred_at` (UTC seconds ending in `Z`), `event_type` and `amount_cents`. Billing supports `invoice_paid` with nonnegative integer cents; CRM supports `lead_created` and `lead_qualified` with an explicit null amount. Both producers use the same synthetic account IDs. Amounts assume one currency (USD). Each batch contains 1–1,000 records and may be up to 256 KiB. Event and account IDs use 1–64 ASCII letters, digits, dots, underscores or hyphens; a billing amount is capped at one billion cents.

<!-- /coderabbit-ai-generated:v1 -->
- One fact represents one immutable event, keyed by `(source, event_id)`. Repeating the same event is safe. A changed payload for an existing identity or a malformed record rejects the batch. The event's UTC date drives reporting, so an older event is included when it arrives.
- `fact_event` joins to `dim_account` and `dim_date`. The daily report groups the event facts once by account and date, avoiding multiplication from billing-to-CRM joins. CRM measures count events; they do not count distinct leads or calculate conversion. Account/date pairs with no events have no row.
- Import the UTF-8 CSV through **Get Data → Text/CSV** in Power BI Desktop, or through your BI tool's CSV connector. Set `event_date` to Date, `account_id` to Text, and the count and cents fields to Whole Number. Plot summed `paid_amount_cents` by date (divide by 100 for USD), with an account filter. Refresh after the late batch to see January 2 change and January 3 remain the same. The CSV contents are tested locally; Desktop refresh and published dashboards are unverified.
- SQLite commits warehouse changes before CSV publication. A failed export leaves the prior CSV in place; replay the load to republish from the warehouse safely. Use one local operator per run directory. The lab uses small batches and rebuilds the BI snapshot from the accumulated facts; it has no distributed writer, streaming checkpoint, or historical copies of exported snapshots.

## Portability map

**Tested locally** means the included tests execute the named behavior on the bundled fixtures. **Design only** identifies a managed mapping with no hosted execution, credentials, or compatibility test. Preserve the tested event key, validate staging before committing, and reject conflicting payloads before any insert-only merge.

| Target | Coverage | Mapping and next verification |
| --- | --- | --- |
| PySpark, SQLite, Airflow | Tested locally | Typed transformation, event-date bucketing, transactional SQL insert and replay, and DAG task ordering through CSV. |
| Databricks | Design only | Run the Spark transformation in a job, stage valid events in Delta, then merge on source and event ID. Check merge conflict handling and late-day report results. |
| Snowflake | Design only | Stage JSONL with COPY, validate typed rows, and merge into fact and dimension tables in a transaction. Replace SQLite-specific SQL and compare results with the fixture CSV. |
| AWS S3 | Design only | Land immutable batches under batch-ID keys and publish reports to versioned keys. Verify retries and publish a manifest or pointer for readers instead of assuming filesystem rename semantics. |
| AWS Glue | Design only | Catalog the landing schema and run the Spark transformation in a Glue job. Verify the chosen Glue Spark version and do not use bookmarks as the sole event deduplication mechanism. |
| AWS EMR | Design only | Run validation and transformation as a Spark step against S3, and replace the driver-side SQLite write with a transactional table sink. Verify retry behavior and results against the local fixtures. |
| AWS Kinesis | Design only | Add a streaming source ahead of the same validation and merge boundary. Verify checkpoint recovery, duplicate sequence delivery and events older than the report date already seen. Avoid dropping late events unless a documented retention policy calls for it. |
