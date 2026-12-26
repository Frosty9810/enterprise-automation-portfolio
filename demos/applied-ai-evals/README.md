<!-- coderabbit-ai-generated:v1 -->

# Applied AI and MCP evaluation lab

Compare a LangGraph workflow and a Strands Agents tool loop on the same synthetic procedures. Both call a local MCP server for evidence, send it to the Anthropic Messages adapter, and apply the same citation verifier. The default command runs entirely offline after dependencies are installed.

## Run

From this directory, with Python 3.14 and [uv](https://docs.astral.sh/uv/):

```sh
uv venv --python 3.14 .venv
uv pip sync --python .venv/bin/python requirements.txt
.venv/bin/python lab.py
.venv/bin/python -m unittest discover -v
```

The JSON report lists each decision, expected decision and exact match. A mismatch gives a nonzero exit status. Add `--case conflicting` to inspect an individual fixture. The score covers both the reason for abstaining and the complete citation when answered.

## What ran

| Component | Evidence |
| --- | --- |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/graph-api) | Runs a two-node graph: look up the assigned topic, then obtain and verify a proposal. |
| [Strands Agents](https://strandsagents.com/latest/documentation/docs/user-guide/concepts/model-providers/custom_model_provider/) | Runs a real SDK agent with a custom scripted model. The SDK dispatches the lookup tool, feeds the result into the second turn, and returns the proposal. The fixture scripts the tool choice; the comparison does not measure autonomous tool selection. |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x) | A real client and FastMCP server exchange MCP messages over subprocess stdio. The server exposes one tool that reads bundled excerpts. The dispatcher rejects other tool names and invalid arguments before sending an RPC. Strands additionally binds the tool to one call for the case's assigned topic. |
| [Anthropic Messages API](https://platform.claude.com/docs/en/api/messages) | The real Anthropic SDK constructs a Messages request and decodes a synthetic response from an in-process HTTP transport. Offline runs use a dummy key and a fixed fixture URL. The stub exercises request wiring and response handling; proposal text is authored. |
| Live provider | Optional Anthropic route for one case through LangGraph. No live request or provider credential was used in validation. |

Both runners matched **9 of 9** fixture labels. The cases cover an exact citation, missing evidence, conflicting revisions, a stale revision, an altered quote, a citation from another topic, invalid type, malformed JSON, and a model abstention.

The verifier accepts a citation only when its procedure ID, revision and verbatim excerpt match a retrieved source. It abstains when the lookup is empty or excerpts disagree, then handles missing, malformed and unsupported proposals. Exact topic lookup is driven by the fixture. Quote matching does not establish semantic relevance to a free-form question. Conflict detection compares strings and does not select a newer revision or infer precedence. These scores characterize agreement with authored fixtures only.

## Optional live run

With `ANTHROPIC_API_KEY` set in your environment, pass a Messages API model ID available to your account:

```sh
.venv/bin/python lab.py --live --case grounded --model "$ANTHROPIC_MODEL"
```

Set `ANTHROPIC_MODEL` first or replace it with a model ID. This makes one request to Anthropic with the selected synthetic question and retrieved excerpts. It can incur charges. No live output is part of the offline score.

## Portfolio audit

Reviewed the descriptions and changed files of these four open PRs. The lab starts at PR #70's head, `b5b98e4781aaf60313555a087c8152f27c54806f`.

| Source | Existing coverage and gap |
| --- | --- |
| [PR #70: governed recovery and capability map](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/70) | [Billing recovery](../../demo-lab/billing/recovery.py) uses LlamaIndex `SummaryIndex` with exact topic filtering and a LangChain Core rule in a LangGraph flow. The [capability map](../../demo-lab/capabilities.json) marks Strands uncovered. No MCP SDK lookup was found at this revision. |
| [PR #56: support citation diagnostics](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/56) | Tests lexical and scoped retrieval against labeled synthetic support questions. This lab adds Messages SDK and MCP transport coverage. |
| [PR #59: routing policy comparison](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/59) | Compares prewritten proposals and synthetic budget units. This lab compares two orchestration runtimes using the same verifier and storage-free MCP lookup. |
| [PR #72: standalone stack demos](https://github.com/Frosty9810/enterprise-automation-portfolio/pull/72) | Adds an OpenAI Responses example and cosine retrieval over synthetic vectors. Its provider and retrieval examples cover different interfaces from Anthropic Messages and MCP. |
