# How the catalog questions were labeled

A separate Codex agent wrote these questions after receiving and reading the 18 frozen USGS glossary and query-reference passages in `corpus.json`. The questions are an authored challenge set. They carry no claim about how often these questions arise in real support traffic. The agent had the evaluation brief and the passages, and had no access to retrieval outputs during labeling. No ranking or threshold selection was performed as part of this label preparation.

| Frozen input | Bytes | SHA-256 |
| --- | ---: | --- |
| `corpus.json` | 8,578 | `e13cc13599aa2b516e814408f17b4822f2003ba856fc72513884df60355a6cf6` |
| `evaluation-labels.json` | 8,759 | `2d4cd07c73ca616eb09e727a283f3d9cb144ee21fe2fc1855d98ffb17368aecd` |
| `development-labels.json` | 2,715 | `7d65f40f5bddf73c35e4424e64f8f890b57a2fb144b30381ea6d7895f5a3b579` |

The evaluation file has 12 answerable questions and six unsupported questions. The development file has four answerable and two unsupported questions for threshold selection. Automated checks confirmed distinct question IDs and question text across splits, verified all gold passage IDs against the frozen corpus and confirmed that the answerable development questions and answerable evaluation questions have disjoint gold passages.

For an answerable case, each entry in `gold_ids` can independently support the stated `required_fact`. Evaluation question 11 accepts two sources because both parameter entries state the same default. An unsupported case has an empty gold list. Its `required_fact` names the missing information and its rationale explains the gap. Unsupported judgments apply to these 18 selected passages.

The label author performed a self-check against the corpus. A second reviewer's agreement or disagreement must be recorded separately. Keep these original files and their digests if a later reviewer proposes a correction.
