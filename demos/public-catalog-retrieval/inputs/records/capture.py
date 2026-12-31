"""Fetch a new set of official source bytes into an explicitly named, new directory."""

import argparse
import hashlib
import json
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

TREASURY = "https://api.usaspending.gov/api/v2/references/toptier_agencies/?format=json"
CENSUS = "https://www2.census.gov/geo/docs/reference/state.txt"
ECB = "https://data-api.ecb.europa.eu/service/data/EXR/D.GBP+JPY+USD.EUR.SP00.A"
DATES = ("2025-01-06", "2025-06-30")
QUERIES = {
    "treasury.json": TREASURY,
    "census.txt": CENSUS,
    **{
        f"ecb-{day}.csv": f"{ECB}?startPeriod={day}&endPeriod={day}&format=csvdata&detail=dataonly"
        for day in DATES
    },
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    destination = parser.parse_args().destination
    if destination.exists():
        parser.error("Choose a new destination directory.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staged = Path(temporary) / "sources"
        staged.mkdir()
        receipts = {}
        for name, url in QUERIES.items():
            path = staged / name
            result = subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--location",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--max-time",
                    "45",
                    "--max-filesize",
                    "1000000",
                    "--header",
                    "Accept-Encoding: identity",
                    "--output",
                    str(path),
                    "--write-out",
                    "%{url_effective}\\n%{content_type}",
                    url,
                ],
                check=True,
                stdout=subprocess.PIPE,
                text=True,
                timeout=50,
            )
            effective, content_type = result.stdout.splitlines()
            raw = path.read_bytes()
            receipts[name] = {
                "url": url,
                "effective_url": effective,
                "observed_at": datetime.now(UTC).isoformat(),
                "content_type": content_type,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            print(name, len(raw), receipts[name]["sha256"], flush=True)
        (staged / "capture.json").write_text(
            json.dumps(receipts, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        staged.rename(destination)


if __name__ == "__main__":
    main()
