<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:e72ec627f9dff107f82cfbf45fdc1c93bf5c315ee86f3a033b2443989b7b51e3 -->

# Failed invoice → reviewed Case recovery

An open synthetic invoice is linked to a critical integration outage. Escalate the Case without initiating a payment. One fixture, one organization, one isolated RevenueOS run. This is local workflow evidence, not a deployment.

## Three-minute walkthrough

From the repository root, use Node 24 and Python 3.14. Install once (network required):

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt -r demo-lab/billing/requirements.txt
npm ci --prefix demo-lab --no-audit --no-fund
```

1. **0:00** Run `.venv/bin/python demo-lab/billing/smoke.py`. It needs free port 5681, imports the disabled manual workflow into the lab n8n profile and executes it twice. It starts its own temporary ledger, scripts the reviewer and removes the databases on exit. Missing engine, failed requests or wrong totals fail the command. [Recorded result and input hashes](../../reports/billing-recovery.json).
2. **1:00** Inspect AR-04 revision 3, section Critical outage in [procedures.json](procedures.json). Compare Medium → High and the local escalation owner. The procedure authorizes no payment. Missing or multiple matches escalate for investigation; a changed corpus invalidates approval.
3. **2:00** Trace acknowledgement_lost → existing_update_reconciled. Two deliveries, one attempt, one local effect. Run `.venv/bin/python -m unittest discover -s demo-lab/billing -v` for denial, stale Case, conflict, restart and duplicate checks.

## Take the reviewer seat

For a persistent manual run, after the smoke exits, start `.venv/bin/python demo-lab/billing/service.py`. In another terminal:

```sh
node demo-lab/n8n.mjs import:workflow --input=demo-lab/billing/intake.json
node demo-lab/n8n.mjs execute --id=BillingRecovery1 --rawOutput
base=http://127.0.0.1:5681
curl -fsS "$base/graphql" --json '{"query":"{case(event:\"evt_demo\"){status digest proposal{reviewer citations{id revision section instruction}} receipt{recordId expectedRevision before{Priority OwnerId} patch{Priority OwnerId} localEffects history{kind}}}}"}'

```

Without n8n, `curl -fsS "$base/events" --json @demo-lab/billing/event.json` exercises only the HTTP path. Inspect the digest, fields and citation first. Replace DIGEST below. Use deny instead of approve to close without a write. For a lost acknowledgement use:

```sh
curl -fsS "$base/decision" --json '{"event":"evt_demo","reviewer":"revops-reviewer","digest":"DIGEST","action":"approve","outcome":"timeout_after"}'
curl -fsS "$base/decision" --json '{"event":"evt_demo","reviewer":"revops-reviewer","digest":"DIGEST","action":"reconcile"}'
curl -fsS "$base/metrics.csv"
```

After restart, query first. For approved with no returned result, resend the identical approval; RevenueOS checks revision and resumes the same intent. For uncertain, reconcile only. On stale evidence stop and investigate. To reset this single scenario stop the service and move `demo-lab/.runtime/billing` aside. Never split the two databases. A crash preparing a proposal may leave an unreferenced pending simulation, with no write authority.

## Acceptance boundaries and next checks

- [Recovery](recovery.py): strict Stripe-shaped JSON subset, manual POST, no signature verification. LlamaIndex SummaryIndex enumerates the tiny corpus; exact topic filtering and a LangChain Core rule inside LangGraph select review or escalation. No embeddings, model, semantic judgement or hosted account. Approval happens outside the graph in SQLite. Profile names simulate roles; trusted local files and single operator only.
- [Receiver](receiver.mjs): existing Salesforce simulator, normalized Case UPDATE. No Salesforce API, collection, notification or live payment. Saved [SQL](metrics.sql) groups by status. For Power BI import metrics.csv as UTF-8 comma-separated text; status is text, cases/replays/observed_effects whole numbers. Replace the snapshot on refresh. Observed effects reflect last returned receipts, potentially stale after interruption. Validate Desktop totals against SELECT * FROM recovery_metrics before publishing.
- **Proposed handoff only:** filter completed receipts with one effect. Make custom webhook → lookup HubSpot company by synthetic invoice reference → set custom recovery_status=completed and recovery_case_id=receipt.recordId. Zapier Catch Hook → deduplicate on receipt.receiptId → queue internal QA task with case ID only. Neither channel changes lifecycle stage or contacts a customer. Verify replay and missing company holds before enabling either. [GoHighLevel contact planner](../../integrations/ghl-n8n/contract.mjs) remains a separate consent boundary.
- [Coverage backlog](../capabilities.json): each next field is a testable follow-up. Application themes summarize supplied evidence; no per-employer attribution or completeness claim.

<!-- /coderabbit-ai-generated:v1 -->
