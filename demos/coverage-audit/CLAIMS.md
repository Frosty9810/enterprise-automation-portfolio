# Coverage-register claims

These claims concern 37 registered capabilities and the evidence paths declared for them. The register preserves its historical baseline and pending links. Treat each row’s maturity and project attribution as a claim for a reviewer to verify. [Source manifest and synthetic-only allowlist](SOURCE.json)

| Claim | Check in the existing suite |
| --- | --- |
| An unmodified register resolves its declared artifacts, with different evidence requirements for design, implementation and simulator maturity. | `the checked-in register resolves the local evidence and covers each area and maturity` |
| A missing artifact and a documentation-only artifact separately prevent promotion to runnable. | `rejects a local-runnable promotion backed by missing evidence` and `rejects a local-runnable promotion backed by README-only evidence` |
| A baseline or pending revision must have a well-formed ID distinct from the Git null sentinel. | `the all-zero Git object ID cannot identify a baseline` and `the all-zero Git object ID cannot identify a pending revision` |
| A single capability cannot list the same PR and path pair twice. Different PRs or paths can coexist. | `pending evidence distinguishes PR and path, and rejects repeated pairs within one capability` |
| An edited billing input or inconsistent Salesforce reconciliation receipt invalidates the scoped simulator evidence. | `rejects a billing receipt after a bound source changes` and `a passing flag cannot substitute for Salesforce reconciliation evidence` |

Run `node --test --test-reporter=spec demos/coverage-audit/register.test.mjs` at the repository root. The repaired Windows suite produced 12 passes, zero failures and zero skips. All named assertions are in the [test source](register.test.mjs). Verify current Ubuntu and Windows job receipts on the exact reviewed commit before acceptance. [Integration PR](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/116)

The earlier independent broad challenge at `de5d0fa5ad1ddc2a7d063db9b3331314a3a48428` rejected 6 of 10 deliberately invalid inputs and accepted its one known-good control. Four invalid inputs passed. The two mechanical repairs address the null revision and duplicate evidence. A fresh, narrower Windows check rejected 5/5 malformed inputs and accepted 3/3 legitimate controls. The cohorts differ, so a new broad score is unmeasured. The other two broad misses were a valid project ID assigned to the wrong work and an invented customer outcome. Each requires an independently trusted project-to-evidence or outcome-to-receipt mapping. Schema validity cannot authenticate arbitrary nonzero Git revisions. Verify the actual Git object and PR association separately.
