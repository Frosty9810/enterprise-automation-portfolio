"""Reconstruct the 17 record cards from the frozen, publisher-native source files.

Check the type and value of the USDA identifier in Treasury's native response.

>>> query("inputs/records/captures/treasury.json",
...       "SELECT value ->> '$.toptier_code', json_type(value, '$.toptier_code') "
...       "FROM json_each(?, '$.results') WHERE value ->> '$.abbreviation' = 'USDA'")
[('012', 'text')]
"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENCIES = ("012", "068", "069", "089", "097")
AREAS = ("02", "06", "11", "15", "72", "78")
CURRENCIES = {"GBP": "pounds sterling", "JPY": "Japanese yen", "USD": "US dollars"}
DATES = ("2025-01-06", "2025-06-30")
FILES = {"treasury.json", "census.txt", *(f"ecb-{day}.csv" for day in DATES)}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_sources(folder):
    manifest = json.loads((folder / "capture.json").read_bytes())
    if set(manifest) != FILES:
        raise ValueError("unexpected source file set")
    files = {}
    for name, meta in manifest.items():
        raw = (folder / name).read_bytes()
        if len(raw) != meta["bytes"] or sha(raw) != meta["sha256"]:
            raise ValueError(f"source differs from capture manifest: {name}")
        files[name] = raw
    return manifest, files


def card(key, title, source, url, locator, text):
    return {
        "id": key,
        "title": title,
        "source": source,
        "url": url,
        "locator": locator,
        "text": text,
        "sha256": sha(text.encode("utf-8")),
    }


def select(rows, column, keys):
    selected = {}
    for row in rows:
        key = row[column]
        if key in keys:
            if key in selected:
                raise ValueError(f"duplicate source key: {key}")
            selected[key] = row
    if set(selected) != set(keys):
        raise ValueError(f"missing expected source key: {set(keys) - set(selected)}")
    return [selected[key] for key in keys]


def project(folder):
    meta, data = read_sources(folder)
    cards = []
    for row in select(json.loads(data["treasury.json"])["results"], "toptier_code", AGENCIES):
        code, name, abbr = row["toptier_code"], row["agency_name"], row["abbreviation"]
        cards.append(
            card(
                f"treasury.{code}",
                name,
                "treasury",
                meta["treasury.json"]["url"],
                f"results[toptier_code={code}]",
                f"The USAspending top-tier agency code for {name} is {code}. "
                f"The agency abbreviation is {abbr}.",
            )
        )
    areas = csv.DictReader(io.StringIO(data["census.txt"].decode("utf-8")), delimiter="|")
    for row in select(areas, "STATE", AREAS):
        code, abbr, name, ns = (row[k] for k in ("STATE", "STUSAB", "STATE_NAME", "STATENS"))
        cards.append(
            card(
                f"census.{code}",
                name,
                "census",
                meta["census.txt"]["url"],
                f"row[STATE={code}]",
                f"The Census state or state-equivalent record for {name} has "
                f"FIPS code {code}, postal abbreviation {abbr}, and GNIS identifier {ns}.",
            )
        )
    for day in DATES:
        name = f"ecb-{day}.csv"
        rates = list(csv.DictReader(io.StringIO(data[name].decode("utf-8"))))
        if len(rates) != len(CURRENCIES):
            raise ValueError(f"unexpected number of ECB rows on {day}")
        for row in select(rates, "CURRENCY", CURRENCIES):
            currency, rate = row["CURRENCY"], row["OBS_VALUE"]
            series = f"EXR.D.{currency}.EUR.SP00.A"
            if (
                row["KEY"],
                row["FREQ"],
                row["CURRENCY_DENOM"],
                row["EXR_TYPE"],
                row["EXR_SUFFIX"],
                row["TIME_PERIOD"],
            ) != (series, "D", "EUR", "SP00", "A", day):
                raise ValueError(f"unexpected observation identity: {row}")
            cards.append(
                card(
                    f"ecb.{currency}.{day}",
                    f"{currency} per EUR on {day}",
                    "ecb",
                    meta[name]["url"],
                    f"row[KEY={series},TIME_PERIOD={day}]",
                    f"On {day} the ECB daily reference exchange rate was {rate} "
                    f"{CURRENCIES[currency]} ({currency}) per euro (EUR).",
                )
            )
    return {"version": "three-publisher-public-records-v1", "passages": cards}


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--captures", type=Path, default=ROOT / "captures")
    parser.add_argument("--write-new", type=Path, help="write a new corpus file exclusively")
    args = parser.parse_args()
    corpus = project(args.captures)
    if args.write_new:
        with args.write_new.open("x", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(corpus, indent=2, ensure_ascii=False) + "\n")
    elif corpus != json.loads((ROOT / "corpus.json").read_bytes()):
        raise SystemExit("record cards differ from publisher fields")
    print(f"{len(corpus['passages'])} record cards reconstructed from four publisher responses")


if __name__ == "__main__":
    main()
