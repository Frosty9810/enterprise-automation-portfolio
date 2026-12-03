# F07 CRM duplicate review queue

Run a synthetic contact-batch triage with Node.js 24:

~~~sh
node demo-lab/run-crm-duplicate-review.mjs
node --test demo-lab/crm-duplicate-review.test.mjs
~~~

The queue considers exact trimmed, lowercased email matches within one requested tenant. The fixture produces a two-record preview, a hold for conflicting ownership and consent, and a hold for a three-record cluster. A contact from another tenant, a missing email and an unmatched address are counted separately. The routine validates the entire batch before returning a result, including rows from other tenants. IDs must be unique across all supplied rows.

For a two-record group, record IDs determine a stable preview order. The existing F07 pair checker compares names, owners, consent and editable fields. The queue lists expected revisions, conflicts and the names of fields a preview could fill. The report omits email, name, owner, company and phone fields and patch values. Use opaque synthetic IDs because record IDs appear verbatim. A larger group stays together for manual review because choosing a pair could overlook another conflicting record.

Open **/flagships#F07** after starting `node demo-lab/server.mjs`. Choose **Load duplicate batch**, then run the current evidence. The page uses the same public synthetic fixture as the CLI. It shows one preview candidate, one conflicting pair and one multi-record hold, plus excluded/missing/unmatched counts.

Choose **Inspect pair** to load the two original records into a separate preview. This clears the current acknowledgement and export state and requires a fresh evaluation; it does not review, merge or archive anything. A larger cluster stays together for manual stewardship, with no arbitrary pair-selection control. The original two-record apply/undo fixture remains the default and can be restored with the normal reset control.

The batch queue is read-only with respect to CRM records. The local desk saves a source-bound analysis receipt and requires an analyst acknowledgement before export. That reviewed export includes the full original input, including foreign and unmatched rows; the summary's omitted fields are not an export-redaction or anonymity guarantee. Source changes invalidate old analysis evidence. Analyst labels remain unauthenticated fixtures and grant no operational authority.

The input needs a stable ID per record and the existing F07 record fields. It uses synthetic records, does no fuzzy matching or address-alias inference, and has no Salesforce API connection.
