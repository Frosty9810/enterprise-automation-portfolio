# Coverage-register harness card

| Item | Operating contract |
| --- | --- |
| Context | Start with the base tree, candidate SHA, the 37-capability register, its declared source files, and linked artifacts and receipts. Record the revision for every CI or reviewer result. Identify any pending evidence at its own PR and revision. [Input manifest](SOURCE.json) |
| Tools | Node 24, `register.mjs`, `report.mjs`, the built-in Node test runner and local filesystem. Git or GitHub is needed separately to establish a revision’s authenticity. |
| Constraints | Check local paths, maturity prerequisites and scoped receipt consistency. Source owners must substantiate semantic attribution and customer results. Report generation only reads and formats the register. |
| Verification | From the repository root, run `node demos/coverage-audit/report.mjs` and `node --test --test-reporter=spec demos/coverage-audit/register.test.mjs`. Expected suite count on this repair is 12 passed, 0 failed, 0 skipped. Check the general workflow’s dedicated Ubuntu and Windows matrix and a second reviewer’s receipts. [Claims and test names](CLAIMS.md) |
| Correction | Record the earliest failing candidate, smallest wrong outcome and expected rejection. Repair a scoped invariant, run the normal register and fault injection again, then have an independent reviewer test fresh inputs. Keep the first result and all misses. To withdraw the change, revert the reviewed repair commit and rerun the same suite on the target branch. |
| Sandbox | Ordinary runs read repository files. Fault injections mutate in-memory copies or create temporary directories with controlled missing, documentation-only or changed source files. Node cleans the temporary directories. The demo requires zero provider calls or credentials during CI. |

Each change to an evidence source requires a new hash comparison and review. Use the 90-day source-review interval as a backstop. Reconcile historical pending rows against the source that actually landed before changing a maturity grade. [Revision and refresh policy](SOURCE.json)
