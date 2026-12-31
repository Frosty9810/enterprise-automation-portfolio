"""Reconstruct and verify the frozen USGS catalog documentation corpus offline.

Count reconstructed passages from the API reference and field glossary separately.

>>> query("inputs/usgs/corpus.json",
...       "SELECT value ->> '$.source' AS source, count(*) FROM json_each(?, '$.passages') "
...       "GROUP BY source ORDER BY source")
[('api', 9), ('comcat', 9)]
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from capture_publication import staged_capture  # noqa: E402

ROOT = Path(__file__).resolve().parent
URLS = {
    "comcat": "https://earthquake.usgs.gov/data/comcat/data-eventterms.php",
    "api": "https://earthquake.usgs.gov/fdsnws/event/1/",
}
FIELDS = ("id", "ids", "locationSource", "magSource", "net", "sources", "status", "time", "updated")
PARAMETERS = (
    "catalog",
    "contributor",
    "endtime",
    "eventid",
    "limit",
    "offset",
    "orderby",
    "starttime",
    "updatedafter",
)
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
BLOCK = set("br dd dl dt li p small ul".split())


def check(condition, error):
    if not condition:
        raise ValueError(error)


def digest(data):
    return sha256(data).hexdigest()


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


@dataclass
class Element:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def descendants(self, tag=None):
        for child in self.children:
            if isinstance(child, Element):
                if tag is None or child.tag == tag:
                    yield child
                yield from child.descendants(tag)

    def text(self):
        return "".join(
            (" " + child.text() + " " if child.tag in BLOCK else child.text())
            if isinstance(child, Element)
            else child
            for child in self.children
        )

    def normalized(self):
        return " ".join(self.text().split())


class Document(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.root = Element("document")
        self.stack = [self.root]
        self.feed(raw.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Element(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def following_definition(graph, match):
    results = []
    for dl in graph.descendants("dl"):
        nodes = [c for c in dl.children if isinstance(c, Element)]
        for index, node in enumerate(nodes[:-1]):
            if node.tag == "dt" and match(node) and nodes[index + 1].tag == "dd":
                results.append(nodes[index + 1])
    check(len(results) == 1, "Ambiguous or missing glossary definition")
    return results[0]


def extract(source, doc, title):
    if source == "comcat":
        section = following_definition(doc, lambda node: node.attrs.get("id") == title)
        body = following_definition(section, lambda node: node.normalized() == "Description")
        return title, f"dt[id={title}] + dd / dl / dt[Description] + dd", body.normalized()

    matches = []
    for row in doc.descendants("tr"):
        cells = [c for c in row.children if isinstance(c, Element) and c.tag == "td"]
        if len(cells) == 4 and cells[0].normalized() == title:
            matches.append((row, cells[3]))
    check(len(matches) == 1, f"Ambiguous or missing parameter row {title}")
    row, body = matches[0]
    return row.attrs.get("id", "parameters"), f"tr[td[1]/code={title}] / td[4]", body.normalized()


def rebuild(root):
    sources = json.loads((root / "sources.json").read_bytes())
    check(set(sources) == set(URLS), "Unexpected source set")
    passages = []
    for source, titles in [("comcat", FIELDS), ("api", PARAMETERS)]:
        meta = sources[source]
        snapshot = f"snapshots/{source}.html"
        check(
            meta["url"] == URLS[source] and meta["snapshot"] == snapshot,
            f"Unexpected source {source}",
        )
        raw = (root / snapshot).read_bytes()
        check(
            len(raw) == meta["octets"] and digest(raw) == meta["sha256"], f"Source drift: {source}"
        )
        doc = Document(raw).root
        fragments = [element.attrs["id"] for element in doc.descendants() if "id" in element.attrs]
        for title in titles:
            anchor, locator, text = extract(source, doc, title)
            check(
                text and fragments.count(anchor) == 1,
                f"Missing text or ambiguous fragment: {source}/{title}",
            )
            passages.append(
                dict(
                    id=f"{source}.{title}",
                    title=title,
                    source=source,
                    url=meta["url"] + "#" + anchor,
                    locator=locator,
                    text=text,
                    sha256=digest(text.encode("utf-8")),
                )
            )
    return {"version": "usgs-catalog-metadata-v1", "passages": passages}


def verify(root):
    corpus = json_bytes(rebuild(root))
    check(
        corpus == (root / "corpus.json").read_bytes(), "Projected corpus differs from captured HTML"
    )
    receipt = json.loads((root / "receipt.json").read_bytes())
    check(receipt["corpus_sha256"] == digest(corpus), "Corpus identity differs from receipt")
    check(
        receipt["sources_manifest_sha256"] == digest((root / "sources.json").read_bytes()),
        "Source manifest differs from receipt",
    )
    total = len(json.loads(corpus)["passages"])
    check(total == receipt["passages"] == 18, "Unexpected passage count")
    print(
        f"{total} passages reconstructed from 2 original HTML captures. Corpus SHA-256 {digest(corpus)}"
    )


def refresh(destination):
    with staged_capture(destination, "receipt.json") as stage:
        (stage / "snapshots").mkdir()
        sources = {}
        for source, url in URLS.items():
            request = Request(url, headers={"Accept-Encoding": "identity"})
            with urlopen(request, timeout=45) as response:
                raw = response.read(1_000_001)
                check(len(raw) <= 1_000_000, "Documentation response exceeds the capture limit")
                snapshot = f"snapshots/{source}.html"
                (stage / snapshot).write_bytes(raw)
                sources[source] = {
                    "url": url,
                    "snapshot": snapshot,
                    "retrieved_at_utc": datetime.now(UTC).isoformat(),
                    "content_type": response.headers.get("Content-Type"),
                    "octets": len(raw),
                    "sha256": digest(raw),
                    "http_date": response.headers.get("Date"),
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
        manifest = json_bytes(sources)
        (stage / "sources.json").write_bytes(manifest)
        corpus = json_bytes(rebuild(stage))
        (stage / "corpus.json").write_bytes(corpus)
        receipt = {
            "stage": "new capture for comparison with the frozen benchmark",
            "passages": len(json.loads(corpus)["passages"]),
            "sources_manifest_sha256": digest(manifest),
            "corpus_sha256": digest(corpus),
            "matches_frozen_passages": corpus == (ROOT / "corpus.json").read_bytes(),
        }
        (stage / "receipt.json").write_bytes(json_bytes(receipt))
        verify(stage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--refresh", type=Path, metavar="NEW_DIRECTORY")
    args = parser.parse_args()
    if args.refresh is None:
        verify(ROOT)
    else:
        refresh(args.refresh)
