<!-- coderabbit-ai-generated:v1 -->

# CRM provider contract lab

Run from `demos/crm-contracts/` with Node 24. No install, credentials, tunnels or running services are needed.

```sh
node lab.mjs
node lab.mjs handoff.json
node --test lab.test.mjs
```

The first command starts an ephemeral loopback stub, reads both HubSpot pages, and submits and replays one event per contact. Expect `updated` for `ghl-a` (a 429 followed by one write) and `reconciled` for `ghl-b` (one write, no response before the deadline, then a confirming read). Each replay returns the saved receipt, and the trace should show exactly two writes. The file command exercises only `ghl-b`; expect one write and two receipts for the same event. Each command starts with fresh synthetic state and closes its listener on exit.

## Ownership and recovery

| Boundary | Behavior |
| --- | --- |
| HubSpot | `GET /crm/v3/objects/contacts` reads selected properties and follows `paging.next.after`. Email is trimmed and lowercased; name components are trimmed and joined. Source stages `lead`, `salesqualifiedlead`, and `customer` map to `prospect`, `qualified`, and `customer`. A handoff cannot override the source stage. |
| Identity | Static source ID → contact ID links and a fixed GoHighLevel location are trusted lab configuration. Email is display data. Every destination read checks contact ID and location. Unlinked contacts are rejected; there is no create or upsert. |
| GoHighLevel | `GET /contacts/:id` reads the destination; `PUT /contacts/:id` writes the dedicated synthetic lifecycle custom field. Name, email, phone and other custom fields are owned by the destination and stay as they were. |
| Retry | The stub's first `ghl-a` write returns a pre-write 429 with `Retry-After: 0`. The client tries once more. Exact duplicate events reuse their receipts; a changed payload under the same event ID fails. A fresh event for a stage already present produces an `unchanged` receipt. |
| Uncertain write | A timeout or 5xx triggers a read, never an immediate resend. If the linked destination shows the expected value, the receipt is `reconciled`. Otherwise it stays `uncertain`: replaying the same event rechecks by read, and new events for that contact are held. The test suite shows the no-effect case. |

The stub implements only the shapes needed here. It assumes the dedicated custom field already exists, that updating it leaves other fields intact, and that a committed value is immediately visible on read. Its receipts and holds are in memory and last one process. A matching value confirms the observed lab state; it cannot establish which actor wrote it. The lab does not implement OAuth, live custom field provisioning, outbound connectors, durable deduplication, or a general rate limit policy. Restart resets the synthetic scenario; it is not a procedure for clearing a real uncertain write. See the [HubSpot contacts reference](https://developers.hubspot.com/docs/api-reference/legacy/crm/objects/contacts/guide) for the source surface.

## Native handoff recipes

Both recipes produce [handoff.json](handoff.json). Use three text fields: `eventId = sample-102`, `contactId = 102`, and `lifecycle = qualified`. Keep `102` a string. Copy the resulting JSON object to a local file and pass that path to `node lab.mjs`. Use the same event ID for the same logical submission. The local lab verifies the stage and chooses the destination.

**Make:** Create a draft scenario with [JSON → Create JSON](https://apps.make.com/json#create-json). Add a data structure with the three text fields above (or generate it from the fixture); populate all three inputs with the sample values. Run once with scheduling disabled. Open the execution bubble and copy the JSON output string as the file contents, without wrapping it in another object.

**Zapier:** Create a draft Zap with a Schedule by Zapier trigger (for example, Every Day) and test the trigger in the editor. Add [Code by Zapier → Run JavaScript](https://help.zapier.com/hc/en-us/articles/8496310939021-Use-JavaScript-code-in-Classic-Zaps). In Input Data, set the three named keys to their sample values. Test the action using this code, then copy the value of the `handoff` output field as the file contents. Leave the Zap unpublished.

```js
return { handoff: JSON.stringify({
  eventId: inputData.eventId,
  contactId: inputData.contactId,
  lifecycle: inputData.lifecycle,
}) };
```

These are editor recipes, with no Make blueprint or Zap template export. Hosted execution was not verified. No platform step calls a CRM or the lab; the manual file transfer is the handoff. The local check uses the included sample, and provider behavior is verified only against the stub.

## Scope audit

| Existing work | Overlap and gap |
| --- | --- |
| [HubSpot](../../26%20HubSpot/README.md), [Close CRM](../../25%20Close%20CRM/README.md) | Both point to the CRM-01 business fixture. This lab adds a HubSpot contacts HTTP contract; it does not add a Close adapter. |
| [GoHighLevel planner](../../integrations/ghl-n8n/README.md), [GoHighLevel build evidence](../../24%20GoHighLevel/README.md) | The existing planner previews consent-gated upserts and the main lab has a local contact simulator. This exercise adds a separate read/update contract for prelinked contacts, with a source-owned lifecycle and destination readback. |
| [Make](../../22%20Make.com/README.md), [Zapier](../../23%20Zapier/README.md) | Existing translation plans explain behavior to preserve. The recipes above give exact editor inputs and a sample that the isolated lab can run. |
| [n8n](../../21%20n8n/README.md), [Salesforce](../../27%20Salesforce/README.md) | Existing local n8n wrappers and Salesforce RevenueOS cover workflow and Salesforce behavior separately. No new n8n workflow or Salesforce adapter is needed here. |
| [#55](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/55), [#61](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/61) | #55 covers native n8n campaign intake and replay. #61 covers CRM duplicate review against saved source records. Neither adds HubSpot or GoHighLevel lifecycle synchronization. |
| [#66](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/66), [#70](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/70), [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | #66 covers native n8n Salesforce proposal replay. #70 provides Salesforce case recovery and the capability map; this lab is based on its head `b5b98e4`. #72 includes standalone Salesforce read examples and other stack demos. |
