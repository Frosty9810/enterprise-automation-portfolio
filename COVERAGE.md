<!-- coderabbit-ai-generated:v1 -->

# Portfolio coverage

The combined branch for [PR #70](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/70) includes PRs #71–#81, #83 and #84. The billing report repair from #82 landed through #71. The evidence column links to the demos on this branch. See the [inventory](PROJECT-INVENTORY.md), [capability map](demo-lab/capabilities.json) and [evidence register](demos/coverage-audit/README.md) for additional context.

Rows cover named stack technologies, interfaces and requested patterns across portfolio builds, declared designs and pending demos. Aliases share a row. Transitive packages, incidental mentions and business domains are excluded. Local means runnable with prerequisites; design or recipe means no demonstrated execution. No hosted provider acceptance is inferred. Counts are fresh passes only; **unknown** means no verified isolated count here. The same linked suite is counted once across rows.

Employer demand reflects the three public role descriptions linked in the table. High marks a core requirement or a role-defining technology. Med marks a named tool or preference. Unknown means this sample provides insufficient evidence. P0 marks a low-cost gap for a core requirement, P1 a core gap requiring more implementation or infrastructure, P2 a secondary gap and P3 existing coverage or an unranked item. Counts belong to the linked suites and may appear on several rows.

| Technology | Evidence | Runnable scope | Verified tests | Employer demand | Priority |
|---|---|---|---|---|---|
| .NET | [Demo README](demos/dotnet-reconciliation/README.md) · [#79](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/79) | Local webhook consumer and tests | [14 xUnit + 4 HTTP checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/79#pullrequestreview-6513489648) | unknown | P3 |
| Accelerate | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | unknown | P3 |
| AgentDojo | [03-trustgate.md](47%20Automation%20Blueprints/2026%20Research-to-Production/03-trustgate.md) | Research design only | unknown | unknown | P3 |
| Agentforce | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| Airtable | [README.md](28%20Airtable/README.md) | Design | unknown | unknown | P3 |
| Amazon EMR | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P1 |
| Amazon Kinesis | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P1 |
| Amazon Redshift | [Role stack](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | Dedicated runtime unverified | unknown | [Med](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P2 |
| Amazon S3 | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P1 |
| Anthropic Messages API (Claude) | [Demo README](demos/applied-ai-evals/README.md) · [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | Adapter; live call unknown | unknown | unknown | P3 |
| Apache Airflow | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Local data pipeline | [4 tests + 3 pipeline runs per path](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77#pullrequestreview-6513476896) | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P3 |
| Apache Kafka | [Demo README](demos/kafka-postgres/README.md) · [#80](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/80) | Local payment worker | [14 recovery checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/80#pullrequestreview-6513477073) | unknown | P3 |
| Apex | [capabilities.json](demo-lab/capabilities.json) | Gap; no verified execution | unknown | unknown | P3 |
| API pagination | [Demo README](demos/crm-contracts/README.md) · [#73](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) | Local HTTP stub, lifecycle writes only | [5 CRM contract tests](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73#pullrequestreview-6513476099) | unknown | P3 |
| Audit logging | [recovery.py](demo-lab/billing/recovery.py) | #70 local invoice simulation; agent comparison [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | unknown | unknown | P3 |
| AWS | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P1 |
| AWS Glue | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P1 |
| C# | [Demo README](demos/dotnet-reconciliation/README.md) · [#79](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/79) | Local webhook consumer and tests | [14 xUnit + 4 HTTP checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/79#pullrequestreview-6513489648) | unknown | P3 |
| CargoWise | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| CI/CD | [Workflow](.github/workflows/validate-portfolio.yml) | GitHub Actions validation | [Successful run](https://github.com/Frosty9810/enterprise-automation-portfolio/actions/runs/51804885039) | [Med](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P3 |
| Claude Code | [README.md](20%20Claude%20Code/README.md) | Documentation | unknown | unknown | P3 |
| Close CRM | [README.md](14%20SaaS/README.md) | Main workflow targets; provider execution unknown | unknown | unknown | P3 |
| Cloudflare Workers | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| Databricks | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P1 |
| Dataverse | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| dbt Core | [Demo README](demos/dbt-analytics/README.md) · [#81](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/81) | Local incremental analytics | [21 data tests per valid build](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/81#pullrequestreview-6513489932) | unknown | P3 |
| Delta Lake | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | unknown | P3 |
| Descartes | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| Docker | [Demo README](demos/docker/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Local image build and container execution | [1 build + 2 container runs](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | [Med](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P3 |
| DocTR | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| Dotloop | [README.md](07%20Real%20Estate/README.md) | Main RE-02 design | unknown | unknown | P3 |
| DuckDB | [Demo README](demos/dbt-analytics/README.md) · [#81](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/81) | Local incremental analytics | [21 data tests per valid build](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/81#pullrequestreview-6513489932) | unknown | P3 |
| Dynamics 365 | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| ESLint | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| Event webhooks | [service.py](demo-lab/billing/service.py) | #70 local HTTP; variables fix [#71](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/71) | unknown | unknown | P3 |
| Excel | [PORT-OS-B2B-SAAS-PLAYBOOK.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-B2B-SAAS-PLAYBOOK.md) | Operational context only | unknown | unknown | P3 |
| FastAPI | [Demo README](demos/fastapi/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Standalone local examples | [4 HTTP checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | [High](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P3 |
| GGUF | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| Git | [Repository](https://github.com/Frosty9810/enterprise-automation-portfolio) | Version control and PR history | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P3 |
| GitHub Actions | [validate-portfolio.yml](.github/workflows/validate-portfolio.yml) | Hosted CI on the PR heads linked in the review evidence | unknown | unknown | P3 |
| Gmail | [README.md](07%20Real%20Estate/README.md) | Main RE-02 design | unknown | unknown | P3 |
| GoHighLevel (GHL) | [README.md](demos/appointment-recovery/README.md) | Batch 3 simulated calendar; [#73](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) contact stub | [1 smoke](demos/appointment-recovery/run.mjs) | [High](https://apply.workable.com/pavago/j/0FCC09C981/) | P3 |
| Google Drive | [PORT-OS-B2B-SAAS-PLAYBOOK.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-B2B-SAAS-PLAYBOOK.md) | Operational context only | unknown | unknown | P3 |
| Google Workspace | [README.md](07%20Real%20Estate/README.md) | Main RE-02 design | unknown | unknown | P3 |
| Grafana | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| GraphQL (graphql-core) | [service.py](demo-lab/billing/service.py) | #70 local HTTP; variables fix [#71](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/71) | unknown | unknown | P3 |
| HashiCorp Vault | [05-veilrag.md](47%20Automation%20Blueprints/2026%20Research-to-Production/05-veilrag.md) | Research design only | unknown | unknown | P3 |
| HubSpot | [Demo README](demos/crm-contracts/README.md) · [#73](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) | Local HTTP stub, lifecycle writes only | [5 CRM contract tests](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73#pullrequestreview-6513476099) | unknown | P3 |
| Hugging Face Transformers | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | [High](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P1 |
| Java | [Demo README](demos/typed-integrations/README.md) · [#75](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/75) | Local typed CLI | [8 contract tests + JAR smoke](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/75#pullrequestreview-6513476558) | unknown | P3 |
| JavaScript | [store.test.mjs](demos/appointment-recovery/store.test.mjs) | Batch 3 local event replay; no webhook transport | [8](demos/appointment-recovery/store.test.mjs) | unknown | P3 |
| jsdom | [package.json](demo-lab/package.json) | Main local DOM tests | unknown | unknown | P3 |
| KoboToolbox | [Demo README](demos/kobo-xlsform/README.md) · [#78](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/78) | Offline form compilation and submission fixtures | [7 tests + 3 local checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/78#pullrequestreview-6513489460) | unknown | P3 |
| Kubernetes | [03-trustgate.md](47%20Automation%20Blueprints/2026%20Research-to-Production/03-trustgate.md) | Research design only | unknown | unknown | P3 |
| LangChain Core | [recovery.py](demo-lab/billing/recovery.py) | #70 local invoice simulation; agent comparison [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | unknown | [High](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P3 |
| LangGraph | [recovery.py](demo-lab/billing/recovery.py) | #70 local invoice simulation; agent comparison [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | [4 tests + 9 cases per runner](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76#pullrequestreview-6513476715) | unknown | P3 |
| llama.cpp | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| LlamaIndex | [recovery.py](demo-lab/billing/recovery.py) | #70 local invoice simulation; agent comparison [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | unknown | unknown | P3 |
| Make.com | [Demo README](demos/crm-contracts/README.md) · [#73](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) | Editor recipes; hosted execution unknown | unknown | unknown | P3 |
| Maven | [Demo README](demos/typed-integrations/README.md) · [#75](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/75) | JAR build | [8 contract tests + JAR smoke](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/75#pullrequestreview-6513476558) | unknown | P3 |
| MCP | [Demo README](demos/applied-ai-evals/README.md) · [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | Local server | [4 tests + 9 cases per runner](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76#pullrequestreview-6513476715) | unknown | P3 |
| Microsoft Presidio | [05-veilrag.md](47%20Automation%20Blueprints/2026%20Research-to-Production/05-veilrag.md) | Research design only | unknown | unknown | P3 |
| MLflow | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | unknown | P3 |
| Modal | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| monday CRM | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| MongoDB | [Billing ledger](demos/mongodb/README.md) | Local MongoDB 8.0.20 with PyMongo | [8 integration tests passed](https://github.com/Frosty9810/enterprise-automation-portfolio/actions/runs/51958721962) | [High](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P3 |
| MySQL | [README.md](34%20Database%20Schemas/README.md) | Catalog targets | unknown | unknown | P3 |
| n8n | [workflow.json](demos/appointment-recovery/workflow.json) | Batch 3 native local CLI; [main wrappers](reports/n8n-local-executions.json) | [1 smoke](demos/appointment-recovery/run.mjs) | unknown | P3 |
| NetSuite | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| Next.js | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| Node.js | [store.test.mjs](demos/appointment-recovery/store.test.mjs) | Batch 3 local event replay; no webhook transport | [8](demos/appointment-recovery/store.test.mjs) | unknown | P3 |
| NumPy | [README.md](14%20SaaS/README.md) | Main local churn model | unknown | unknown | P3 |
| Odoo | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| ONNX Runtime | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | unknown | P3 |
| Open Policy Agent | [03-trustgate.md](47%20Automation%20Blueprints/2026%20Research-to-Production/03-trustgate.md) | Research design only | unknown | unknown | P3 |
| OpenAI Responses API | [Demo README](demos/openai/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Client example; live call unknown | [fixture run only](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | unknown | P3 |
| OpenTelemetry | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| OpenVINO | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| PaddleOCR | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| pgvector | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| Pipedrive | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| Playwright | [Demo README](demos/playwright/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Standalone local examples | [1 Chromium test](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | unknown | P3 |
| PostCSS | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| PostgreSQL | [Demo README](demos/kafka-postgres/README.md) · [#80](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/80) | Local Kafka payment ledger; [main DDL](14%20SaaS/SAAS-04%20Usage-Based%20Billing%20Reconciliation%20and%20RevRec%20Pipeline/build/schema.sql) | [14 recovery checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/80#pullrequestreview-6513477073) | unknown | P3 |
| Power Automate | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| Power BI | [Demo README](demos/dbt-analytics/README.md) · [#81](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/81) | CSV handoff only; [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) import guide | unknown | unknown | P3 |
| Prometheus | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| Pydantic | [recovery.py](demo-lab/billing/recovery.py) | #70 local validation | unknown | unknown | P3 |
| PySpark (Apache Spark) | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Local data pipeline | [4 tests + 3 pipeline runs per path](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77#pullrequestreview-6513476896) | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P3 |
| Python | [recovery.py](demo-lab/billing/recovery.py) | #70 local invoice simulation; agent comparison [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | unknown | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P3 |
| PyTorch | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | unknown | P3 |
| Qdrant | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| QuickBooks Online | [README.md](14%20SaaS/README.md) | Main workflow targets; provider execution unknown | unknown | unknown | P3 |
| Qwen | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| Raspberry Pi 5 | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| Ray | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| Ray Data | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | unknown | P3 |
| React | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site build | unknown | unknown | P3 |
| Redis | [01-atlasgraph.md](47%20Automation%20Blueprints/2026%20Research-to-Production/01-atlasgraph.md) | Research design only | unknown | unknown | P3 |
| REST | [service.py](demo-lab/billing/service.py) | #70 local HTTP; variables fix [#71](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/71) | unknown | [High](https://jobs.teamstation.dev/jobs/779/hiring-ai-powered-data-integration-engineer) | P3 |
| Retry/backoff | [Demo README](demos/crm-contracts/README.md) · [#73](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) | Local HTTP stub, lifecycle writes only | unknown | unknown | P3 |
| Salesforce | [SALESFORCE-REVENUEOPS.md](demo-lab/SALESFORCE-REVENUEOPS.md) | Main local RevenueOS simulator, reviewed effects | unknown | unknown | P3 |
| Salesforce Bulk API 2.0 | [Demo README](demos/salesforce/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Query examples; sandbox results unknown | [fixture run only](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | unknown | P3 |
| Salesforce Flow | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| Salesforce REST API | [Demo README](demos/salesforce/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Query examples; sandbox results unknown | [fixture run only](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | unknown | P3 |
| Salesforce Tooling API | [Demo README](demos/salesforce/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Query examples; sandbox results unknown | [fixture run only](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72#pullrequestreview-6513489216) | unknown | P3 |
| SAP Business One | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |
| scikit-learn | [README.md](14%20SaaS/README.md) | Main local churn model | unknown | unknown | P3 |
| Shopify | [README.md](15%20E-Commerce/README.md) | Main local synthetic events | unknown | unknown | P3 |
| Slack | [README.md](14%20SaaS/README.md) | Main workflow targets; provider execution unknown | unknown | unknown | P3 |
| Snowflake | [Demo README](demos/data-engineering/README.md) · [#77](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/77) | Design mapping only | unknown | [Med](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P2 |
| SOQL | [Demo README](demos/salesforce/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Query examples; sandbox results unknown | unknown | unknown | P3 |
| SQL | [store.test.mjs](demos/appointment-recovery/store.test.mjs) | Batch 3 local event replay; no webhook transport | [8](demos/appointment-recovery/store.test.mjs) | [High](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P3 |
| SQLite | [store.mjs](demos/appointment-recovery/store.mjs) | Batch 3 real SQL, proposal outbox only | [8](demos/appointment-recovery/store.test.mjs) | unknown | P3 |
| Strands Agents | [Demo README](demos/applied-ai-evals/README.md) · [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | Scripted local comparison | [4 tests + 9 cases per runner](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76#pullrequestreview-6513476715) | unknown | P3 |
| Stripe | [recovery.py](demo-lab/billing/recovery.py) | #70 local invoice simulation; agent comparison [#76](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/76) | unknown | unknown | P3 |
| Structured outputs | [DOCKSIDE.md](demo-lab/DOCKSIDE.md) | Main local grammar and validation | unknown | unknown | P3 |
| Supabase | [PORT-OS-COST-MODEL.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-COST-MODEL.md) | Cost model only | unknown | unknown | P3 |
| Tailscale | [04-docksideslm.md](47%20Automation%20Blueprints/2026%20Research-to-Production/04-docksideslm.md) | Research design only | unknown | unknown | P3 |
| Tailwind CSS | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| TensorRT-LLM | [02-chronosrank.md](47%20Automation%20Blueprints/2026%20Research-to-Production/02-chronosrank.md) | Research design only | unknown | unknown | P3 |
| Terraform | [Role stack](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | Dedicated runtime unverified | unknown | [Med](https://jobs.teamstation.dev/jobs/829/hiring-data-engineer-python-spark-engineer-for-global-data-systems-mid-level) | P2 |
| Twilio | [README.md](14%20SaaS/README.md) | Main workflow targets; provider execution unknown | unknown | unknown | P3 |
| TypeScript | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site build | unknown | unknown | P3 |
| Vector retrieval | [Demo README](demos/vector-retrieval/README.md) · [#72](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Standalone local examples | unknown | unknown | P3 |
| vinext | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| Vite | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| Webhook idempotency | [store.test.mjs](demos/appointment-recovery/store.test.mjs) | Batch 3 local event replay; no webhook transport | [8](demos/appointment-recovery/store.test.mjs) | unknown | P3 |
| WhatsApp | [PORT-OS-B2B-SAAS-PLAYBOOK.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-B2B-SAAS-PLAYBOOK.md) | Operational context only | unknown | unknown | P3 |
| Wrangler | [package.json](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/site/package.json) | Main site tooling; deployment unknown | unknown | unknown | P3 |
| XLSForm | [Demo README](demos/kobo-xlsform/README.md) · [#78](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/78) | Offline form compilation and submission fixtures | [7 tests + 3 local checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/78#pullrequestreview-6513489460) | unknown | P3 |
| xUnit | [Demo README](demos/dotnet-reconciliation/README.md) · [#79](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/79) | Local webhook consumer and tests | [14 xUnit + 4 HTTP checks](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/79#pullrequestreview-6513489648) | unknown | P3 |
| Zapier | [Demo README](demos/crm-contracts/README.md) · [#73](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/73) | Editor recipes; hosted execution unknown | unknown | unknown | P3 |
| Zoho CRM | [PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md](48%20Enterprise%20Workflows/IMP-01%20Import%20Company%20Agent%20Operating%20System/PORT-OS-CRM-AND-UNIVERSAL-ARCHITECTURE.md) | Architecture comparison only | unknown | unknown | P3 |

## Related open work

- CRM intake [#55](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/55), consent [#57](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/57), cohort corrections [#60](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/60) and duplicate review [#61](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/61) complement the [local booking ledger](demo-lab/reservation-ledger.mjs). The appointment lab reconciles independent bookings without changing contact lifecycle fields.
- Support evaluation [#56](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/56), routing [#59](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/59), GTM verification [#58](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/58) and receipt inspection [#62](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/62) cover different decisions. Inspection alone creates no effect.
- RevenueOS queue [#63](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/63), restart drills [#64](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/64) and interview [#65](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/65) cover local operations. Native workflow [#66](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/66) and Python operator [#67](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/67) prepare and replay proposals; these are not Salesforce writes.
- Workshop navigation [#68](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/68) and review preparation [#69](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/69) organize evidence. Prepared templates do not establish completed reviews.

<!-- coderabbit-ai-generated:v1 -->

## Scoped acceptance: AI incident triage

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:b6ffec2842010267c490d9133948332aac22802f81b12828f241a08de42a2ab8 -->

The [incident triage demo](demos/ai-triage/README.md) connects versioned runbook evidence to one explicitly reviewed synthetic queue action in a local SQLite workspace. The [claims and validator handoff](demos/ai-triage/CLAIMS.md) cover exact citation verification, escalation, stale content, proposal and review integrity, and replay across CLI processes. This acceptance applies to the tested files and fixture only; it adds no technology rows or live provider evidence.

## Scoped evidence: AI triage recovery

The [advanced checks](demos/ai-triage/CLAIMS.md#advanced-evidence) exercise a local MCP read, exact fixture grants, a single reserved attempt and durable LangGraph resume into the existing review gate. On the Linux working tree based on #70 at `d3be65bf`, 23 medium and 9 advanced tests passed. A fresh walkthrough recorded one server invocation and one synthetic queue row after replay. No hosted model or authenticated identity was tested.

<!-- /coderabbit-ai-generated:v1 -->

<!-- /coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated:v1 -->

## Scoped evidence: backend ingestion and reconciliation

The [backend ingestion demo](demos/backend-ingestion/README.md) covers strict synthetic billing and CRM intake, durable SQLite receipts and local effects, and bounded fixture pagination with persisted per-run reconciliation. The [claims and validator handoff](demos/backend-ingestion/CLAIMS.md) distinguish provider mocks, ASGI tests, separate CLI processes, and real loopback HTTP. The scope is local; tenant labels do not authenticate callers, and the demo performs no live provider reads or writes.

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:c39c834dc744157e780912aa1b32e165eee485e3eb0f0cb7c72e986d4e429b22 -->

## Advanced backend recovery

[Recovery runbook](demos/backend-recovery/README.md) · [Test evidence](demos/backend-recovery/CLAIMS.md) · [Static case study](demos/backend-recovery/case-study.html)

A sequential local CLI spends a durable reservation before crossing between two SQLite files. Fresh processes reconcile an operation-specific receipt and effect after crashes. Synthetic labels only; no hosted provider or distributed delivery guarantee.

<!-- /coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated:v1 -->

## Scoped evidence: USGS PostgreSQL ingestion and replay

The [USGS ingest demo](demos/usgs-postgres/README.md) ingests a real historical catalog extract into PostgreSQL 17 and records a durable, reconciled receipt. The [claims and verification map](demos/usgs-postgres/CLAIMS.md) separates fetched source observations, simulated record faults, mocked refresh tests, and real database execution.

## USGS snapshot backfill and event-time reporting

[Demo and commands](demos/usgs-postgres/README.md#event-time-reporting-and-controlled-backfill) · [Claim-to-test map](demos/usgs-postgres/CLAIMS.md#event-time-and-backfill-extension)

Apply the two versioned USGS catalog snapshots to one local PostgreSQL ledger, including the earlier month after the later month. Compare current UTC day totals with historical batch receipts. Source revisions engineered for tests are labeled fault injection.

## Approval-gated agency onboarding

[Workflow and runbook](demos/agency-onboarding/README.md) · [Evidence map](demos/agency-onboarding/CLAIMS.md)

Five U.S. Treasury agency reference records establish organization identity for an explicitly simulated booking and local operator approval. Native n8n queues and delivers a PostgreSQL handoff. Replay preserves one receipt. The demo uses local evidence and effects.

## Restartable LangGraph analytics

[Analyst walkthrough](demos/langgraph-analytics/README.md) · [Evidence map](demos/langgraph-analytics/CLAIMS.md)

A local analytics workflow routes bounded requests to read-only SQL tools for the verified January USGS catalog. A broader daily breakdown pauses for review, and PostgreSQL preserves the thread across processes. This adds testable query routing, a daily subgraph, and restartable approval to the portfolio.

## Analytics Run Desk

[Operator walkthrough](demos/analytics-console/README.md)

Read-only React and TypeScript viewer for exported LangGraph reports. Browser checks load actual pending and approved results from a PostgreSQL checkpoint, inspect trace and totals, and verify rejection of an invalid report.

- [Salesforce Account reconciliation preview](demos/salesforce-reconciliation/README.md) compares two synthetic scoped exports with verified Treasury reference data and flags conflicting edits and deletions.
