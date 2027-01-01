"""Read-only field proposals from an explicitly pinned observation release.

Inspect how many indexed rows the engine can resolve from each publisher's
native files. The lookup uses this index as its candidate set.

>>> query("frozen/release.json",
...       "SELECT value ->> '$.publisher', count(*), count(DISTINCT value ->> '$.source') "
...       "FROM json_each(?, '$.index') GROUP BY 1 ORDER BY 1")
[('census', 4, 1), ('noaa', 4, 2), ('worldbank', 3, 3)]
"""

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

RELEASE_SHA256 = "314858d0a7bc1677a48137ac092c614471dba18c9644fe53298e1be9f34c2fc8"


class EvidenceError(ValueError):
    """A requested fact cannot be grounded with this evidence."""


def _norm(value):
    """Normalize word separators only. Symbols can change the fact requested."""
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9]+(?:[ _-]+[A-Za-z0-9]+)*", value.strip()
    ):
        return ""
    return re.sub("[ _-]+", "", value.strip().lower())


def _unit_name(value):
    return value.strip().lower() if isinstance(value, str) else ""


def _digest(body):
    return hashlib.sha256(body).hexdigest()


def _pointer(document, path):
    for key in path.lstrip("/").split("/"):
        document = document[int(key)] if isinstance(document, list) else document[key]
    return document


def _same_name(left, right):
    return (
        isinstance(left, str)
        and isinstance(right, str)
        and left.strip().casefold() == right.strip().casefold()
    )


CONTEXT = {
    "census": {"state_name", "state_fips", "postal", "geography_grain"},
    "noaa": {"station_id", "year_month", "datum", "product"},
    "worldbank": {"economy_id"},
}


def _row_matches_index(entry, row, metadata, query):
    identity = entry["identity"]
    publisher = entry["publisher"]
    if publisher == "census":
        return (
            identity["state_fips"] == row["STATE"] and entry["locator"] == "STATE=" + row["STATE"]
        )
    if publisher == "worldbank":
        return identity["economy_id"] == row["id"]
    date = f"{int(row['year']):04d}-{int(row['month']):02d}"
    return (
        identity["station_id"] == metadata["id"]
        and identity["year_month"] == date
        and query.get("station") == [metadata["id"]]
        and all(
            query.get(key) == [entry[index_key]]
            for key, index_key in (
                ("units", "query_units"),
                ("datum", "datum"),
                ("product", "product"),
            )
        )
    )


def _read_row(entry, release, native_dir, cache):
    name = entry["source"]
    manifest = release["native_sources"][name]
    if Path(name).name != name:
        raise EvidenceError("Invalid native filename")
    if name not in cache:
        body = (native_dir / name).read_bytes()
        if len(body) != manifest["bytes"] or _digest(body) != manifest["sha256"]:
            raise EvidenceError("Native bytes do not match the release")
        raw = body.decode("utf-8-sig")
        if entry["publisher"] == "census":
            cache[name] = list(csv.DictReader(io.StringIO(raw), delimiter="|"))
        else:
            cache[name] = json.loads(raw)
    doc = cache[name]
    metadata = {}
    query = {}
    locator = entry["locator"]
    if entry["publisher"] == "census":
        rows = [r for r in doc if "STATE=" + r["STATE"] == locator]
        if len(rows) != 1:
            raise EvidenceError("Native crosswalk row is missing or ambiguous")
        row = rows[0]
    else:
        row = _pointer(doc, locator)
        if entry["publisher"] == "noaa":
            metadata = doc["metadata"]
            query = parse_qs(urlsplit(manifest["url"]).query)
    if manifest["observed_utc"] != entry["observation_utc"] or not _row_matches_index(
        entry, row, metadata, query
    ):
        raise EvidenceError("Native row disagrees with its indexed identity or observation")
    return row, metadata


def _context_valid(publisher, context):
    if set(context) - CONTEXT[publisher]:
        raise EvidenceError("Requested scope or date is outside this release's evidence")
    if any(not isinstance(v, str) or not v.strip() for v in context.values()):
        raise EvidenceError(
            "Context requires nonempty string selectors and exact identifier padding"
        )
    if "geography_grain" in context and _norm(context["geography_grain"]) not in {
        "state",
        "statelevel",
        "stateequivalent",
        "usstate",
        "statesandequivalents",
    }:
        raise EvidenceError("Only state-level records are indexed")


def _matches_entry(entry, context):
    for key, value in entry["identity"].items():
        if key in context and context[key] != value:
            return False
    return all(
        key not in context or _same_name(context[key], entry.get(key))
        for key in ("datum", "product")
    )


def _matches_native(row, context):
    return all(
        key not in context or _same_name(context[key], row.get(native_key))
        for key, native_key in (("state_name", "STATE_NAME"), ("postal", "STUSAB"))
    )


# Alternate field names have one declared agency-specific meaning. Native path
# matching always retains its complete prefix (region.id and incomeLevel.id differ).
CENSUS_NAMES = {
    "statefips": "STATE",
    "statefipscode": "STATE",
    "fips": "STATE",
    "fipscode": "STATE",
    "statename": "STATE_NAME",
    "name": "STATE_NAME",
    "postal": "STUSAB",
    "postalabbreviation": "STUSAB",
    "stateabbreviation": "STUSAB",
    "usps": "STUSAB",
    "uspsabbreviation": "STUSAB",
    "ansi": "STATENS",
    "ansicode": "STATENS",
    "stateansi": "STATENS",
    "stateansicode": "STATENS",
    "gnis": "STATENS",
    "gnisid": "STATENS",
}
WB_NAMES = {
    "economyid": "id",
    "countryid": "id",
    "iso3": "id",
    "iso3code": "id",
    "iso2": "iso2Code",
    "countryname": "name",
    "economyname": "name",
    "capital": "capitalCity",
    "regionname": "region/value",
    "regionlabel": "region/value",
    "administrativeregionname": "adminregion/value",
    "adminregionname": "adminregion/value",
    "incomegroupname": "incomeLevel/value",
    "incomelevellabel": "incomeLevel/value",
    "incomelevelname": "incomeLevel/value",
    "incomegrouplabel": "incomeLevel/value",
    "incomegroupid": "incomeLevel/id",
    "incomegroupcode": "incomeLevel/id",
    "lendingtypelabel": "lendingType/value",
    "lendingtypename": "lendingType/value",
    "regioncode": "region/id",
    "incomelevelcode": "incomeLevel/id",
    "lendingtypecode": "lendingType/id",
    "adminregioncode": "adminregion/id",
    "administrativeregioncode": "adminregion/id",
}
NOAA_NAMES = {
    "meansealevel": "MSL",
    "meantidelevel": "MTL",
    "meanhighwater": "MHW",
    "meanhigherhighwater": "MHHW",
    "meanlowwater": "MLW",
    "meanlowerlowwater": "MLLW",
    "diurnaltidelevel": "DTL",
    "greatdiurnalrange": "GT",
    "meanrangeoftide": "MN",
    "highestwaterlevel": "highest",
    "lowestwaterlevel": "lowest",
    "stationname": "metadata/name",
    "stationid": "metadata/id",
}
NOAA_HEIGHTS = {
    "highest",
    "lowest",
    "MSL",
    "MTL",
    "MHW",
    "MHHW",
    "MLW",
    "MLLW",
    "DTL",
    "GT",
    "MN",
    "DHQ",
    "DLQ",
}


def _representation(publisher, selector, requested_unit):
    name, unit = _norm(selector), _unit_name(requested_unit)
    if publisher == "worldbank" and name in {
        "region",
        "adminregion",
        "incomelevel",
        "incomegroup",
        "lendingtype",
    }:
        branch = {
            "incomegroup": "incomeLevel",
            "incomelevel": "incomeLevel",
            "lendingtype": "lendingType",
        }.get(name, name)
        leaf = {
            "id": "id",
            "code": "id",
            "label": "value",
            "name": "value",
            "value": "value",
            "iso2code": "iso2code",
        }.get(unit)
        return f"{branch}/{leaf}" if leaf else None
    if publisher == "census" and name in {"identifier", "stateidentifier", "statecode"}:
        return {
            "fips": "STATE",
            "statefips": "STATE",
            "ansi": "STATENS",
            "gnis": "STATENS",
            "postal": "STUSAB",
            "usps": "STUSAB",
        }.get(unit)
    return None


def _field_value(entry, row, metadata, selector, requested_unit):
    publisher = entry["publisher"]
    name = _norm(selector)
    paths = {k: v for k, v in row.items() if not isinstance(v, (list, dict))}
    if publisher == "worldbank":
        paths.update(
            {
                f"{outer}/{inner}": val
                for outer, obj in row.items()
                if isinstance(obj, dict)
                for inner, val in obj.items()
            }
        )
        aliases = WB_NAMES
    elif publisher == "noaa":
        paths.update({f"metadata/{k}": metadata[k] for k in ("name", "id")})
        paths.update(
            {
                f"query/{key}": entry[index_key]
                for key, index_key in (
                    ("units", "query_units"),
                    ("datum", "datum"),
                    ("product", "product"),
                )
            }
        )
        aliases = NOAA_NAMES
    else:
        paths = {k: row[k] for k in ("STATE", "STUSAB", "STATE_NAME", "STATENS")}
        aliases = CENSUS_NAMES
    representation = _representation(publisher, selector, requested_unit)
    if "." in selector or "/" in selector:
        # Each explicitly named segment must match its own native path segment.
        segments = selector.strip().removeprefix("/").replace(".", "/").split("/")
        key = next(
            (p for p in paths if [s.lower() for s in segments] == p.lower().split("/")), None
        )
    else:
        key = representation or next(
            (p for p in paths if _norm(p.replace("/", "")) == name), aliases.get(name)
        )
    if publisher == "noaa" and name in ("datum", "units", "product"):
        key = "query/" + name
    if not key or key not in paths:
        raise EvidenceError("Requested field has no exact supported native field mapping")
    value = paths[key]
    if value is None or isinstance(value, (dict, list)) or not str(value).strip():
        raise EvidenceError("Selected native field is unpopulated")
    unit = None
    if publisher == "noaa" and key in NOAA_HEIGHTS:
        unit = entry["height_unit"]
    elif publisher == "worldbank" and key in ("latitude", "longitude"):
        unit = "degrees"
    elif publisher == "noaa" and key in ("HWI", "LWI"):
        unit = "hours"
    if (
        requested_unit is not None
        and not representation
        and _unit_name(requested_unit) not in UNIT_ALIASES.get(unit, set())
    ):
        raise EvidenceError("Requested unit is unsupported by the native field")
    if representation:
        unit = requested_unit
    if key.startswith("metadata/"):
        pointer = "/" + key
    elif key.startswith("query/"):
        pointer = "url." + key.replace("/", ".")
    else:
        pointer = entry["locator"].rstrip("/") + "/" + key
    return key, value, unit, pointer


UNIT_ALIASES = {
    "m": {"m", "meters", "meter", "metres", "metre"},
    "degrees": {"degrees", "degree", "decimal degrees"},
    "hours": {"h", "hr", "hour", "hours"},
}


def review_request(
    request, release_path, native_dir=None, *, expected_release_sha256=RELEASE_SHA256
):
    """Resolve a structured request. Only a unique, byte-verified row can propose a field.

    The default pins the public release. Custom pins are explicit for independent
    fixtures. Question prose is for the human operator; it never supplies a selector.
    """
    result = {
        "status": "review",
        "disposition": "review",
        "field": None,
        "value": None,
        "unit": None,
        "record": None,
        "native_pointer": None,
        "provenance": None,
        "eligible_records": [],
        "gates": {},
        "reason": None,
    }
    gates = result["gates"]
    try:
        release_path = Path(release_path)
        native_dir = Path(native_dir) if native_dir is not None else release_path.parent / "native"
        raw = release_path.read_bytes()
        release_hash = _digest(raw)
        if release_hash != expected_release_sha256:
            raise EvidenceError("Unrecognized release digest")
        release = json.loads(raw)
        gates["release_pin"] = True
        publisher = request["publisher"]
        operator = request["operator"]
        context = operator["context"]
        selector = operator["requested_field"]
        requested_unit = operator.get("requested_unit")
        if (
            publisher not in CONTEXT
            or not isinstance(context, dict)
            or not isinstance(selector, str)
            or not selector.strip()
        ):
            raise EvidenceError("Unsupported publisher or invalid field selectors")
        if set(operator) - {"context", "requested_field", "requested_unit"}:
            raise EvidenceError("Additional operator constraints require review")
        _context_valid(publisher, context)
        gates["supported_scope"] = True
        matches = []
        cache = {}
        for entry in release["index"]:
            if entry["publisher"] != publisher or not _matches_entry(entry, context):
                continue
            row, metadata = _read_row(entry, release, native_dir, cache)
            if _matches_native(row, context):
                matches.append((entry, row, metadata))
                result["eligible_records"].append(entry["id"])
        if len(matches) != 1:
            raise EvidenceError(f"Expected one eligible indexed record, found {len(matches)}")
        entry, row, metadata = matches[0]
        gates.update(unique_record=True, native_bytes=True, native_identity=True)
        key, value, unit, pointer = _field_value(entry, row, metadata, selector, requested_unit)
        gates["populated_exact_field"] = True
        gates["unit"] = True
        source = release["native_sources"][entry["source"]]
        provenance = {
            "release_id": release["release_id"],
            "release_sha256": release_hash,
            "source": entry["source"],
            "url": source["url"],
            "bytes": source["bytes"],
            "sha256": source["sha256"],
            "observed_utc": source["observed_utc"],
            "record_id": entry["id"],
            "locator": entry["locator"],
            "native_field": key,
            "native_pointer": pointer,
            "identity": entry["identity"],
            "grain": entry["grain"],
        }
        if publisher == "noaa":
            provenance.update({k: entry[k] for k in ("datum", "product", "query_units")})
        result.update(
            status="proposal_pending_review",
            disposition="display",
            field=selector,
            value=value,
            unit=unit,
            record=entry["id"],
            native_pointer=pointer,
            provenance=provenance,
            reason="One indexed native field satisfies the structured selectors",
        )
    except (
        OSError,
        UnicodeError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ) as error:
        result["reason"] = str(error)
    return result


def main(argv=None):
    example = (
        'Example input: {"publisher":"noaa","operator":{"requested_field":"MHW",'
        '"requested_unit":"m","context":{"station_id":"0000000","year_month":"2030-07","datum":"STND"}}}'
    )
    parser = argparse.ArgumentParser(description=__doc__, epilog=example)
    parser.add_argument(
        "--release", required=True, type=Path, help="Path to the pinned release.json"
    )
    parser.add_argument(
        "--native-dir", type=Path, help="Native bodies (default: native/ beside the release)"
    )
    parser.add_argument("--request", type=Path, help="One JSON request (default: standard input)")
    args = parser.parse_args(argv)
    try:
        request = json.loads(args.request.read_bytes()) if args.request else json.load(sys.stdin)
    except (OSError, ValueError, UnicodeError) as error:
        parser.exit(2, f"Invalid request: {error}\n")
    print(
        json.dumps(
            review_request(request, args.release, args.native_dir), ensure_ascii=True, indent=2
        )
    )


if __name__ == "__main__":
    main()
