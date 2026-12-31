"""Fetch a new set of official source bytes into an explicitly named, new directory.

Find the two CSV responses and their original byte sizes in the frozen capture manifest.

>>> query("inputs/records/captures/capture.json",
...       "SELECT key, value ->> '$.bytes' FROM json_each(?) "
...       "WHERE value ->> '$.content_type' = 'text/csv' ORDER BY key")
[('ecb-2025-01-06.csv', 248), ('ecb-2025-06-30.csv', 246)]
"""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from capture_publication import staged_capture  # noqa: E402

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
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("destination", type=Path)
    destination = parser.parse_args().destination
    with staged_capture(destination, "capture.json") as staged:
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


if __name__ == "__main__":
    main()
