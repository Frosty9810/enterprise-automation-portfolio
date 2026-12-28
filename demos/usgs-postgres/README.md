<!-- coderabbit-ai-generated:v1 -->

# USGS earthquake ingestion and replay

Load a real catalog extract into PostgreSQL, explain every rejected record, and replay a batch without changing its totals. This is a local portfolio demo for one trusted, sequential operator.

## Source and scope

The [USGS Earthquake Catalog](https://earthquake.usgs.gov/fdsnws/event/1/) returned seven [GeoJSON](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php) features for the fixed January 2025 occurrence window and minimum magnitude 6 query. The bundled response was retrieved on **2026-12-27 at 23:31:30 UTC**. The exact query, full timestamp, feature count and SHA-256 are in [SOURCE.json](SOURCE.json). The measurements and revisions are those returned at retrieval time; they do not reconstruct the catalog as it appeared in January 2025. The limit bounds the response and does not establish completeness outside it.

**Credit: U.S. Geological Survey.** USGS-produced data are U.S. public domain; see the [USGS copyright and credits policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits). This demo ships only the query response. It makes no live service, hazard prediction, alerting, or production ownership claims.

## How it works

```mermaid
flowchart LR
    A["Exact GeoJSON bytes + SOURCE.json"] --> B["Verify provenance and envelope"]
    B --> C["Project fields and compare revision"]
    C --> D["One PostgreSQL transaction"]
    D --> E["Current events"]
    D --> F["Immutable receipt and outcomes"]
    F --> G["Quarantine view + inspection"]
```

The event key is the exact feature ID. Occurrence (`time`) and revision (`updated`) are distinct JSON integers in UTC epoch milliseconds, stored as SQL `bigint`. The projection contains `id, updated, time, mag, place, status, type, net, longitude, latitude, depth`. Unknown source fields stay in the original bytes and do not enter the projection. Coordinates must be a longitude/latitude/depth Point, with longitude within ±180 and latitude within ±90. Negative depth is allowed. Measurements must be finite and fit PostgreSQL `NUMERIC`; explicit null magnitude and place become SQL NULL. Missing projected fields are invalid.

The projection hash uses compact UTF-8 JSON with sorted keys and unescaped Unicode. Measurements become normalized decimal strings (5.0 → `"5"`, negative zero → `"0"`); integer timestamps stay JSON integers and nulls stay null. The raw SHA-256 identifies exact bytes and is independent of the projection hash.

| Outcome | SQL effect |
| --- | --- |
| inserted | No accepted row existed; one event inserted. |
| updated | Strictly greater revision; one event updated. |
| duplicate | Same revision and projection in a new batch; event unchanged. |
| stale | Lower revision; event unchanged. |
| quarantined | Invalid record or same revision with a different projection; event unchanged. |

Outcomes sum to the input count. Each quarantined record carries its batch hash, zero-based index, available ID, reason, and the original record values as JSON text. No deletion is inferred from an absent feature. A broken envelope, duplicate JSON keys, repeated feature IDs in one batch, or bad provenance fails before database writes. An exact raw SHA replay returns the original receipt and creates no rows. The receipt records that batch's effects, and inspection reconciles it with stored outcomes.

## Run locally

From the repository root, with Python 3.14 and Docker Compose:

```bash
cd demos/usgs-postgres
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --wait
export DATABASE_URL=postgresql://demo:demo@127.0.0.1:55432/usgs
docker compose exec -T db psql -U demo -d usgs -Atc 'SELECT version()'

python pipeline.py                     # seed, applying schema on first use
python pipeline.py                     # exact replay
python pipeline.py --inspect 4d9deea28a699beb2d2ca09cebb4d3fa9850955748a46bc2fae3ec8acd48044f
python -m pytest -q -ra
python -m ruff check .
python -m ruff format --check .
```

Compose binds only to loopback and uses disposable credentials. The Windows job in [the workflow](../../.github/workflows/validate-usgs-postgres.yml) instead starts real PostgreSQL 17 from `PGBIN` in a temporary cluster and stops it in `finally`. To run the same Python commands in PowerShell, activate with `.\.venv\Scripts\Activate.ps1` and set `$env:DATABASE_URL` for your disposable loopback database.

On an empty database, the bundled batch above returned: **7 input, 7 inserted, 0 updated, 0 duplicate, 0 stale, 0 quarantined**. A second seed and a separate inspection process returned the same report. [CLAIMS.md](CLAIMS.md) maps the behavior to the exact checks.

### Refresh, recover, or reset

- To refresh explicitly, run `python pipeline.py --refresh`. The fetch uses only the fixed HTTPS URL (no redirects), a 30-second deadline, at most 1 MB, and fewer than 100 records. It validates every projected record before replacing the snapshot and provenance files. Default seed, inspect, and CI use the local snapshot. To refresh in a separate existing directory, pass `--directory PATH` and use the same flag to seed that pair later.
- If a refresh fails in transport or validation, keep using the previous files. If interrupted between the two replacements, restore the known good pair or rerun refresh; seed rejects a mixed pair rather than loading it.
- If a seed stops before a receipt is returned, run the same seed again. A committed batch returns its saved receipt; an uncommitted batch is rolled back and retried. The rollback test forces a real SQL constraint failure after event writes and verifies that all tables remain unchanged.
- For quarantine, inspect the saved receipt and source values. A valid correction must arrive as a new batch. A conflict with an accepted row needs a strictly greater revision to change accepted state. A corrected item with no accepted row inserts normally. Original receipts and quarantine entries remain available.
- To completely reset the disposable Compose database, run `docker compose down -v` and then `docker compose up -d --wait`. The first command removes the volume and its receipts. Restore the bundled snapshot and provenance together if you also want to undo a local refresh.

## Event-time reporting and controlled backfill

The backfill also uses a [February 2025 USGS catalog response](february/snapshot.geojson), retrieved on **2026-12-28 at 09:26:16 UTC**. The [February manifest](february/SOURCE.json) records the exact query, three features, retrieval timestamp, hash and license. Credit: U.S. Geological Survey. Both inputs are snapshots of the revisions returned at retrieval under the [USGS copyright and credits policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits).

Start with an empty demo database using the Compose setup above. Preview needs no database. Apply verifies the named month's manifest, occurrence window and magnitude filter before calling the existing transactional loader.

```bash
python event_time.py backfill february
python event_time.py backfill february --apply
python event_time.py report 2025-01-01 2025-03-01
python event_time.py backfill january --apply
python event_time.py report 2025-01-01 2025-03-01
python event_time.py backfill january --apply
```

The two reports show **3 and 10 current events**, respectively. The last command returns January's original batch receipt. The reporting interval is start inclusive and end exclusive, in UTC, and must span 1 to 62 days. Empty days show zero events and a null maximum. The report reads the current accepted event rows. The existing receipt records the batch's historical outcomes. A newer source revision that changes occurrence time changes which report day owns the event. The tests inject a revision to exercise that case. Querying an empty day is a count of stored events, not a claim that none occurred.

Backfill runs from the committed files. To refresh a named snapshot explicitly, run `python event_time.py refresh february` or substitute `january`. A response outside the selected window fails before replacement. After interruption, use the same backfill command to verify and replay the batch. If the source files mismatch, restore the matched pair from Git or refresh; if the receipt exists, rerunning apply returns it. A fresh database needs its first applied snapshot before reporting. This is a sequential backfill demonstration on catalog snapshots.

