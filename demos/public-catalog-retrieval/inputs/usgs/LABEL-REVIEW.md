# Independent source review of 24 catalog questions

**Accepted all 24 frozen labels.** All 16 answerable questions have sufficient evidence in the named passage or passages. The other eight require information absent from the 18-passage corpus. I found one question that requires a simple arithmetic deduction and one with a possible field-name ambiguity. Both keep their existing labels. The two split files are unchanged.

I prepared the source corpus and reviewed labels authored by a different Codex agent. I independently re-extracted the 18 passages from both saved HTML responses, read the questions and passages, compared plausible alternate sources, and ran structural checks on both files. I had no retrieval outputs or tuned parameters. The judgments cover an agent-authored set of English questions about these two agency references. No human end user or USGS reviewer took part.

| Verified input | Bytes | SHA-256 |
| --- | ---: | --- |
| `corpus.json` | 8,578 | `e13cc13599aa2b516e814408f17b4822f2003ba856fc72513884df60355a6cf6` |
| `development-labels.json` | 2,715 | `7d65f40f5bddf73c35e4424e64f8f890b57a2fb144b30381ea6d7895f5a3b579` |
| `evaluation-labels.json` | 8,759 | `2d4cd07c73ca616eb09e727a283f3d9cb144ee21fe2fc1855d98ffb17368aecd` |

## Development cases

| Case | Verdict | Judgment against the selected sources |
| --- | --- | --- |
| dev-01 | Accept `comcat.locationSource` | Specifies the network that authored the reported location. `comcat.net` concerns the preferred source overall. |
| dev-02 | Accept `comcat.sources` | Identifies the contributor networks and comma delimiter together. `comcat.ids` lists identifiers of the event. |
| dev-03 | Accept `comcat.status` | Directly establishes whether a human reviewed the event. No enumeration of status values is needed. |
| dev-04 | Accept `api.orderby` | Maps the exact `time-asc` option to ascending origin time. The occurrence-time field describes an individual record. |
| dev-05 | Accept unsupported | The glossary gives numeric units and an epoch example. Neither guarantees the number of displayed fractional digits across readable outputs. |
| dev-06 | Accept unsupported | `comcat.sources` explains populated contributor lists. No passage specifies serialization when that list is empty. The question calls it a “contributors property”. The catalog field is `sources`. Under either reading the empty-value rule is absent. |

## Evaluation cases

| Case | Verdict | Judgment against the selected sources |
| --- | --- | --- |
| eval-01 | Accept `comcat.id` | Explicitly permits the preferred identifier to change. The aliases passage contains no stability guarantee. |
| eval-02 | Accept `comcat.ids` | Supplies both associated event identifiers and their separator. `comcat.id` mentions the other field but omits its encoding. |
| eval-03 | Accept `comcat.magSource` | Attributes reported magnitude to its originating network. Neither the location author nor the overall preferred source establishes this. |
| eval-04 | Accept `comcat.net` | Names the preferred source network for one record. The similarly worded API filters describe how search results are selected. |
| eval-05 | Accept `comcat.time` | Gives the epoch, unit and absence of leap seconds for occurrence time. `comcat.updated` gives only part of that fact for a different timestamp. |
| eval-06 | Accept `comcat.updated` | Identifies the latest update and its numeric unit. `api.updatedafter` describes the search parameter and input format. |
| eval-07 | Accept `api.updatedafter` | Filters by edits strictly after the supplied instant. The occurrence-time filters cannot select revisions to older events by edit time. |
| eval-08 | Accept `api.endtime` | Supports both assumed UTC and inclusion at the closing instant. `api.starttime` and `api.updatedafter` share the UTC convention only. |
| eval-09 | Accept `api.limit` | Documents the 20,000-result bound and HTTP 400 for exceeding it. This judgment concerns the stated service contract. No live oversized query was sent. |
| eval-10 | Accept `api.offset` with arithmetic | Gives a one-based result position. After positions 1–25 on a fixed result set, the next is 26. Score the citation as supporting the deduction. A verbatim quote from the source cannot contain the specific number supplied by this scenario. |
| eval-11 | Accept `api.catalog` or `api.contributor` | Each passage independently states the default when both parameters are omitted. `comcat.net` describes a field returned for an event. A single correct answer citation can use either reference. |
| eval-12 | Accept `api.eventid` | The specific-event selection implies inclusion of all origins and all magnitudes. The record-ID glossary entry covers identity only. |
| eval-13 | Accept unsupported | Even taken together, `comcat.ids` and `comcat.id` supply a list and a preferred identifier but give no positional guarantee relating them. |
| eval-14 | Accept unsupported | `api.eventid` covers inclusion of magnitudes. Neither that entry nor the update or magnitude-author fields establishes retention of superseded values. |
| eval-15 | Accept unsupported | `api.limit` counts events per query. No passage supplies requests per client per minute. |
| eval-16 | Accept unsupported | `api.orderby` defines primary keys and directions. `api.offset` defines position. Neither defines an order among equal timestamps. |
| eval-17 | Accept unsupported | `comcat.status` identifies whether a review occurred. Network fields identify organizations. No selected field names the person who reviewed the event. |
| eval-18 | Accept unsupported | `comcat.updated` and `api.updatedafter` establish record timing and filter semantics. Neither gives a maximum delay before the change becomes searchable. |

## Split and scoring checks

- Executed checks found all 24 distinct IDs and normalized question texts, valid in-range gold IDs, and the expected splits of 4/2 and 12/6 answerable/unsupported. The four development gold passages and 13 evaluation gold passages are disjoint. The sole passage with no positive judgment is `api.starttime`. It remains a legitimate neighboring passage in the corpus.
- The wording and topics do overlap. Development and evaluation compare network provenance (`dev-01`, `eval-03`), list encodings (`dev-02`, `eval-02`), human review (`dev-03`, `eval-17`), and sorting (`dev-04`, `eval-16`). These pairs request different facts. The split supports an in-domain diagnostic. It cannot establish generalization to a new domain or independence from the label author’s phrasing.
- For `eval-11`, judge first-citation correctness against either gold ID. If reporting macro recall@3 over all gold passages, retrieving one of its two passages earns 1/2 on that retrieval metric even though the returned passage fully answers the question. Keep the two measures labeled separately. Unsupported judgments apply only to the selected corpus.
