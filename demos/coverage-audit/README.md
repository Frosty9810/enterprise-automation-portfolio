<!-- coderabbit-ai-generated:v1 -->

# Evidence coverage and verification

Every revision must be a 40-character lowercase Git object ID distinct from the all-zero sentinel. The offline check validates its shape. Verify the actual commit and its association with the PR in Git or GitHub before relying on it. Within each capability, each pending PR and path pair may appear once. A path can appear on different PRs and a PR can supply multiple paths. Project ownership and customer outcomes require separate source-backed review.

This register inventories public, synthetic portfolio evidence across eight stack areas. It starts from the capability map and catalog on PR #70. Its unit is a bounded capability, so a SQLite export and a Power BI Desktop import have separate rows.

## Run

Use Node 24. The audit commands need no package install, provider credentials or network access. From the repository root:

```sh
node --test demos/coverage-audit/register.test.mjs
node demos/coverage-audit/report.mjs
```

To save the Markdown, redirect stdout to a file at the repository root so its relative artifact links resolve. The generator checks the register and exits nonzero on invalid evidence. It never runs a listed demo, queries a provider, refreshes a receipt or writes a report file.

To reproduce a particular capability, follow its setup link and run its listed command from the repository root. Use the lab dependency lockfile for Node tests that need packages. Create the root `.venv` and install [requirements-dev.txt](../../requirements-dev.txt) for Python checks; the [billing walkthrough](../../demo-lab/billing/README.md) adds the billing-specific dependencies and n8n setup. For the site build, run `npm ci --prefix '48 Enterprise Workflows/IMP-01 Import Company Agent Operating System/site'` first. Reproducing the Salesforce acceptance command writes an updated tracked report; run it in a disposable checkout when preserving the recorded receipt.

## Update

Edit [register.json](register.json) with one row per distinct scope. Use a stable ID and a concrete next acceptance step. Include repository-relative file paths and a catalog ID where applicable. Use the narrowest supported state:

| State | Required evidence |
| --- | --- |
| `local-runnable` | Implementation and an applicable local test, smoke or build command. The register does not claim a fresh pass. |
| `simulator-validated` | A simulator artifact, reproduction command and checked-in fixture receipt whose bound inputs still match. This grants no live provider acceptance. |
| `source-only` | Implementation or configuration exists, but the scoped runtime outcome is unverified. |
| `design` | Runbook, blueprint or proposed contract. |
| `uncovered` | No qualifying evidence in this checkout for the stated scope. |

Keep open-PR changes under `pending`. Check those paths against the PR's pinned head when updating; the offline audit checks their shape and PR association. When a PR lands, confirm the artifacts are present, run the scoped check, and promote only the supported scope. If a simulator receipt is stale, reproduce it from the current inputs or downgrade the row. The validator checks paths, evidence types, bounded commands and receipt consistency; read the linked source and assertions to confirm the wording of each claim.
