<!-- coderabbit-ai-generated:v1 -->

# dbt incremental billing analytics

This demo uses dbt Core and a local DuckDB file to model synthetic CRM accounts and invoices. It shares the billing and CRM theme with [PR #77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77). That project uses PySpark to validate and transform event batches, SQLite to load them, and Airflow to run the stages. Here, dbt SQL models define the transformations and dbt data tests check the inputs and model grains. There is no scheduler or external service.

## Setup and exercise

Run from `demos/dbt-analytics/` with [uv](https://docs.astral.sh/uv/). Setup downloads the pinned Python version and packages. The demo itself reads local synthetic files.

```sh
uv python install 3.12.13
uv venv --python 3.12.13
uv pip sync requirements.txt
. .venv/bin/activate
python analytics.py verify --output .dbt/daily_account_billing.csv
```

The verifier runs four `dbt build` commands against one fresh temporary DuckDB file. It checks the unique invoice count, exact mart rows, and totals after each valid build. It also compares the exported CSV bytes before and after replay.

| Build | Distinct invoices | Billed (USD cents) | Paid (USD cents) |
| --- | ---: | ---: | ---: |
| Initial fixture | 2 | 17,500 | 10,000 |
| Late batch | 3 | 19,500 | 19,500 |
| Same batch replay | 3 | 19,500 | 19,500 |

The late batch adds a January 2 invoice after January 4 and 5 invoices are already loaded. It also corrects an invoice from 7,500 open cents to 7,000 paid cents and sends the old version again. The fourth build activates a separate negative fixture: tests must flag a duplicate delivery ID, missing date after casting, negative amount, invalid status, unknown account, and conflicting payloads for one invoice version. The verifier expects dbt to exit nonzero, skip the fact model, and preserve the prior fact and mart results.

To inspect the models in a persistent database, run the same valid builds directly:

```sh
mkdir -p .dbt
dbt build --profiles-dir . --full-refresh
dbt build --profiles-dir . --vars '{"billing_batch": 2}'
dbt build --profiles-dir . --vars '{"billing_batch": 2}'
python analytics.py export --db .dbt/analytics.duckdb --output .dbt/daily_account_billing.csv
```

The first command with `--full-refresh` resets the demo fact to batch 1. Use `--vars '{"billing_batch": 2, "bad_input": true}'` with a regular `dbt build --profiles-dir .` to inspect the expected failing tests. Run a valid build again to restore the staging views after that negative run.

## Model and BI contracts

- `stg_crm_accounts` normalizes the account seed; `dim_account` has one current row per account.
- `stg_billing_deliveries` limits the visible fixture batches and normalizes billing fields. The tests require valid values, known accounts, and consistent payloads for repeated versions.
- `fct_invoice` ranks deliveries by source invoice version. DuckDB merges new or newer versions by invoice ID. Billing date is a reporting field, so it does not exclude a late invoice. A higher delivery ID never takes precedence over a higher invoice version.
- `daily_account_billing` joins the fact to current account attributes and groups by billing date and account. Open and paid invoices contribute to billed cents; only paid invoices contribute to paid cents.

Import `.dbt/daily_account_billing.csv` with a CSV connector such as Power BI Desktop **Get data → Text/CSV**. Set `billed_on` to Date, account fields to Text, and the count and cent fields to Whole Number. Sum integer cents before dividing by 100 for USD measures. The export contains only account dates with invoices and uses current account attributes; it is not a historical CRM dimension or cash receipt report.

The fixture models scan visible history to find each invoice's latest version; only changed fact rows are merged. The demo assumes retained delivery history and a new version for each change. It does not model deletions, concurrent writers, source offsets, or transaction-wide rollback across the dbt graph.

Snowflake and BigQuery would need separately pinned dbt adapters, credentials, permissions, and warehouse or dataset configuration. Recheck cast and merge behavior, incremental cost and partitioning, and the export path on the chosen platform. Validation here covers local DuckDB and CSV contents only; managed adapters and Power BI import or refresh were not exercised.
