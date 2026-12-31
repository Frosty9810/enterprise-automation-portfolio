# Salesforce Account reconciliation preview

An operator preparing an Account migration needs to distinguish a routine rename from a local edit or deletion. This offline Python demo compares two **synthetic, complete Account exports for the five-agency scope** against the verified [Treasury reference snapshot](../agency-onboarding/data/SOURCE.json). Each output row shows the external ID, all three names and the decision. The source digest identifies the reference bytes.

From the repository root, with Python 3.12:

```sh
cd demos/salesforce-reconciliation
python preview.py
python -m unittest -v
```

The sample produces one match (012), one proposed rename (068), one proposed creation (089), and two conflicts. For 069, an operator changed the name. For 097, the Account disappeared after the baseline export. Both require investigation. Run with `--baseline FILE --current FILE` to compare another pair of complete scoped exports. An incomplete or filtered export can look like a deletion or an absent record. Confirm export scope before interpreting a proposal.

**Ownership and scope.** This portfolio demo defines a hypothetical text external ID `Agency_Code__c`. Treasury supplies the canonical name. Salesforce operators own other fields, which stay outside the report. The command reads local files and prints JSON. Salesforce org configuration, API access, live migration and approval are outside its evidence scope. See the [existing Salesforce API examples](../salesforce/README.md) for the separate API boundary.

| Claim | Executable evidence |
| --- | --- |
| Five real source IDs yield deterministic decisions, including a local deletion held for review | test_fixture_decisions_and_source_receipt |
| An independently created divergent record requires review | test_new_crm_record_with_different_name_requires_review |
| A local edit that converges on the canonical name is accepted | test_independent_convergence_is_matched |
| Operator notes and export ordering do not change the report | test_crm_owned_fields_and_order_do_not_affect_report |
| Duplicate or unknown external IDs and malformed names fail validation | test_malformed_and_ambiguous_exports_rejected |

To recover from invalid input, correct the export and rerun. To resolve a conflict, inspect the two export versions and the source with the CRM owner before taking any action in the org.
