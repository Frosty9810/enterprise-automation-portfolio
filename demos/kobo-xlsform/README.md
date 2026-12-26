<!-- coderabbit-ai-generated:v1 -->

# Synthetic field incident: KoboToolbox XLSForm and data quality

Generate an XLSForm workbook with the standard `survey`, `choices`, and `settings` sheets. The form captures a required date, incident category, and summary. It also calculates a schema version that travels with the answers. Use only invented incident details.

## Run offline

From this directory, with Python 3.14:

```sh
work=$(mktemp -d)
python3 -m venv "$work/venv"
. "$work/venv/bin/activate"
python -m pip install -r requirements.txt

python incident_demo.py build "$work/incident.xlsx"
xls2xform "$work/incident.xlsx" "$work/incident.xml" --skip_validate
python incident_demo.py ingest fixtures/submissions.json "$work/reconciled"
python -m unittest discover -v
```

`incident.xlsx` is the workbook intended for upload to KoboToolbox. The XML is local compilation evidence. `--skip_validate` skips the external Java-based ODK validator; pyxform still runs its own XLSForm checks. **Kobo hosting, project upload and deployment, Enketo, KoboCollect, and real device offline capture and sync were not tested.**

## Input, reconciliation, and acceptance

The local fixture uses the [Kobo API v2 data endpoint](https://support.kobotoolbox.org/data_endpoint.html) response shape: `count`, `next`, `previous`, and a `results` array. Submission keys such as `_id`, `_uuid`, `meta/instanceID`, and `__version__` follow the [Kobo server's test fixtures](https://github.com/kobotoolbox/kpi/blob/main/kpi/tests/api/v2/test_api_submissions.py). The demo reads a complete single-page snapshot from disk. It rejects incomplete snapshots and never follows pagination links or calls an API.

The form's calculated `schema_version` controls which answers the importer understands. Kobo's `__version__` identifies a deployment and is kept separate. The importer checks the schema version, required answers, date format, and category before grouping valid rows by `_uuid` in an in-memory SQLite database. Identical normalized answers for the same UUID count once, even if delivery metadata differs. If valid rows disagree on the answers for a UUID, all valid rows for that UUID go to quarantine. Each run reconciles a single snapshot from scratch.

| Fixture IDs | Expected outcome |
| --- | --- |
| 101, 105 | Accepted and exported |
| 102 | Duplicate UUID with the same answers as 101 |
| 103 | Unsupported schema version |
| 104 | Required category missing |
| 106, 107 | Conflicting answers for the same UUID; both quarantined |

The command prints **2 accepted, 1 duplicate, 4 quarantined**. Inspect the output directory:

- `accepted.csv`: two accepted rows, in input order. Formula-like summaries are prefixed with an apostrophe for spreadsheet export.
- `reconciliation.json`: seven per-row decisions with input position, source ID, and outcome. Counts reconcile as `7 = 2 + 1 + 4`. Review a quarantined row by looking up its position in the original snapshot.
