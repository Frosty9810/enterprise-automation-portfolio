# Analytics Run Desk

A read-only React and TypeScript console for analysts inspecting a local LangGraph run. It reads an exported report in the browser and displays its review state, node trace, source hash and daily counts. Review decisions stay in the analytics CLI. The console shows the source hash recorded by that CLI, and verifies the structure and totals of the imported report.

The walkthrough reuses the seven verified [USGS January 2025 events](../usgs-postgres/SOURCE.json), retrieved 2026-12-27 at 23:31:30 UTC. Credit: U.S. Geological Survey. Data and retrieval terms are in the source manifest and the [USGS credit policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits).

## Run the walkthrough

Use Node 24, Python 3.14 and Docker Compose. From this directory on Linux or macOS:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r ../langgraph-analytics/requirements.txt
docker compose -f ../langgraph-analytics/compose.yaml up -d --wait
export DATABASE_URL=postgresql://demo:demo@127.0.0.1:55434/analytics
python capture.py
npm ci
npm run dev
```

Open the loopback URL Vite prints. Import `reports/pending.json` and inspect the pending decision and source. Then open `reports/approved.json`; it is the same thread after a separate process resumes the checkpoint. The two generated reports stay local. The capture script simulates the operator decision for the walkthrough. For an interactive decision, follow the [analytics CLI commands](../langgraph-analytics/README.md).

The browser tests use these actual exports. Run `npx playwright install chromium` and `npm test` after capturing the reports. They verify pending and approved screens, the shared thread ID, a zero-event day, mobile-width layout and the invalid-report state. The intended users are analysts and solutions engineers. The scope is a local portfolio feature.

