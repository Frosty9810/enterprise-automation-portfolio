# Frozen USGS catalog metadata passages

The corpus contains nine ComCat field descriptions and nine API parameter descriptions from the USGS Earthquake Hazards Program. An importer can use them to look up what a catalog field means or which filter a query accepts. A separate evaluator authored the questions after the source freeze. A second reader checked every label against the passages before either retrieval method was scored.

| File | Purpose |
| --- | --- |
| `corpus.json` | The frozen text for label authors and retrieval implementations. Each passage has a stable ID, source key, section title, URL fragment, precise local locator, text and normalized-text SHA-256. |
| `sources.json` | Capture URLs, UTC observations, response headers, byte counts and hashes for both original HTTP response bodies. |
| `snapshots/` | The exact HTML captured with identity encoding. The verifier reads these files as text. Their navigation, scripts, images and outgoing links are outside the corpus. |
| `receipt.json` | Corpus and source-manifest hashes, attribution, passage counts and normalization rules. |
| `verify.py` | Standard-library parser that re-extracts the passages, resolves each locator and checks complete-file digests offline. |
| `evaluation-labels.json` and `development-labels.json` | Eighteen evaluation questions and six development questions with expected evidence or reasons to abstain. Keep them outside the retrieval index. |
| [Label authorship](LABEL-AUTHORSHIP.md) and [independent audit](LABEL-REVIEW.md) | The label digests, authorship, evidence for each case, alternatives and limitations. |

Run `python -B verify.py` from this folder. Expected output includes **18 passages reconstructed from 2 original HTML captures** and the corpus hash `e13cc13599aa2b516e814408f17b4822f2003ba856fc72513884df60355a6cf6`. Each passage digest covers its UTF-8 `text` alone. The corpus digest also covers its ID, title and provenance. The URL for each time filter points to the Parameters section of the API page. The exact matching table row is recorded in `locator` because those three rows have no HTML IDs.

Both source pages describe the agency's own catalog and query implementation. The selected passages contain agency documentation without outside author credits. The rights determination applies to those excerpts. The capture retains the linked anchor text where it appears in the paragraph and fetches no linked assets or external specifications. USGS marks its authored information as U.S. public domain and asks for attribution. Credit the U.S. Geological Survey, Earthquake Hazards Program. [Field glossary](https://earthquake.usgs.gov/data/comcat/data-eventterms.php) · [API reference](https://earthquake.usgs.gov/fdsnws/event/1/) · [Copyrights and credits](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits)

To compare the current source with the frozen passages, run `python -B verify.py --refresh new-capture` from this directory. The command fetches two public pages, reconstructs the same 18 locators, and writes `matches_frozen_passages` in the new receipt. The destination must be new. The API page generates time examples when a request arrives, so another fetch can change the raw digest while leaving all 18 passages identical. Capture timestamps document when the pages were observed. The publisher does not date each definition individually.
