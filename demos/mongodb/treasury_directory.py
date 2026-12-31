"""Recover and reconcile the frozen USAspending directory against loopback MongoDB."""

import argparse
import json
import sys
from pathlib import Path

from bson.json_util import CANONICAL_JSON_OPTIONS, dumps
from ledger import local_client
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.write_concern import WriteConcern

AGENCY_DEMO = Path(__file__).resolve().parents[1] / "agency-onboarding"
sys.path.insert(0, str(AGENCY_DEMO))
import source  # noqa: E402

SNAPSHOT = AGENCY_DEMO / "data"
DIGEST = "affaa2ebc2cdd0931ba8fa1c74a09230c28ad1bc0b5e313e36d2ab4fc7fd1808"
COLLECTION = "treasury_agencies_v1"


def expected_documents(directory):
    rows, digest = source.load_registry(directory)
    if digest != DIGEST:
        raise ValueError("directory differs from the pinned Treasury snapshot")
    return {
        f"{digest}:{code}": {"_id": f"{digest}:{code}", "source_sha256": digest, **row}
        for code, row in rows.items()
    }


def compare(collection, expected):
    missing = set(expected)
    changed = []
    unexpected = []
    for document in collection.find():
        key = document["_id"]
        # BSON Code also subclasses str. Only plain BSON strings identify an agency.
        if type(key) is not str or key not in expected:
            unexpected.append(json.loads(dumps(key, json_options=CANONICAL_JSON_OPTIONS)))
            continue
        missing.discard(key)
        if document != expected[key]:
            changed.append(key)
    return {
        "source_sha256": DIGEST,
        "expected_count": len(expected),
        "missing": sorted(missing),
        "changed": sorted(changed),
        "unexpected": sorted(unexpected, key=lambda key: json.dumps(key, sort_keys=True)),
        "verified": not (missing or changed or unexpected),
    }


def run(database, command, directory=SNAPSHOT):
    expected = expected_documents(directory)
    collection = database.get_collection(COLLECTION, write_concern=WriteConcern(w=1, j=True))
    evidence = compare(collection, expected)
    if command == "reconcile":
        return evidence
    if command != "apply":
        raise ValueError("expected apply or reconcile")
    if evidence["changed"] or evidence["unexpected"]:
        raise ValueError(f"existing directory conflict: {json.dumps(evidence)}")
    inserted = 0
    for key in evidence["missing"]:
        document = expected[key]
        try:
            collection.insert_one(document)
            inserted += 1
        except DuplicateKeyError:
            # Another loader may have inserted this identity after our initial scan.
            if collection.find_one({"_id": key}) != document:
                raise
    evidence = compare(collection, expected)
    if not evidence["verified"]:
        raise ValueError(f"incomplete Treasury directory: {json.dumps(evidence)}")
    return {**evidence, "inserted": inserted, "already_present": len(expected) - inserted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("apply", "reconcile"))
    parser.add_argument("--database", default="treasury_directory_demo")
    parser.add_argument("--directory", type=Path, default=SNAPSHOT)
    args = parser.parse_args()
    try:
        with local_client() as client:
            evidence = run(client[args.database], args.command, args.directory)
    except (ValueError, OSError, PyMongoError) as error:
        parser.exit(1, f"US Treasury directory: {error}\n")
    print(json.dumps(evidence, indent=2))
    return 0 if evidence["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
