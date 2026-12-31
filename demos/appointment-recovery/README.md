<!-- coderabbit-ai-generated:v1 -->

# Appointment recovery

From the repository root with Node 24 (verified with 24.21.0):

```sh
npm ci --prefix demo-lab --no-audit --no-fund
node --test demos/appointment-recovery/store.test.mjs
node demos/appointment-recovery/run.mjs
```

Installation needs registry access. The eight [SQLite tests](store.test.mjs) need only Node. The last command is one integration smoke: [run.mjs](run.mjs) imports the inactive [workflow](workflow.json) into a temporary n8n 2.38.1 profile and executes it by ID. The manual trigger feeds seven synthetic GoHighLevel-shaped snapshots into a Code node. The runner consumes the actual node output, checks it against independent [F11](../../demo-lab/reservation-ledger.mjs) reservations and verifies one pending SMS reschedule proposal (a, revision 2). No credentials, hosted requests, dispatcher or messages.

To inspect persistence, append a fresh disposable SQLite path to the last command, then repeat with that path. Expect seven replays and the same single proposal. Omit the path for fresh in-memory assertions.

## Reading the result

- The feed is scoped to location lab and calendar consult. Each appointment has a prelinked contact. Revision is a synthetic increasing snapshot number covering status, contact-specific SMS rescheduling permission and DND. Changes require a new revision. This is a fixture contract, not a provider API or global consent service.
- n8n proposes only explicit no-shows with affirmative consent and DND explicitly off. [SQLite reconciliation](store.mjs) rechecks the decision. An older revision is recorded as stale; duplicate keys replay only matching content. Invalid scope, changed identity or conflicting content abort the batch.
- Decisions describe each delivery. The outbox is the final result. Newer cancellations, rescheduling, attendance and permission changes retract proposals. Missing, mismatched or cancelled local bookings remove candidates even on replay. Restoring eligibility requires a fresh feed revision.
- Reservation setup precedes ingestion. One transaction covers feed receipts, current appointments and the outbox. The rollback test forces an insert failure after a deletion and checks all three tables before retry.

The [CRM lab](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) addresses contact lifecycle fields. This lab covers calendar reconciliation only. Hosted calendar ingestion, independent permission streams and delivery remain unverified.
