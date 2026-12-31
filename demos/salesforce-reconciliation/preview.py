"""Preview Salesforce Account name reconciliation against a verified Treasury snapshot."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENCIES = ROOT.parent / "agency-onboarding"
sys.path.insert(0, str(AGENCIES))
from source import decode, load_registry  # noqa: E402


def index_export(rows, allowed_codes):
    if not isinstance(rows, list):
        raise ValueError("expected a complete Account export array")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected an Account object")
        code = row.get("Agency_Code__c")
        name = row.get("Name")
        if not isinstance(code, str) or code not in allowed_codes or code in result:
            raise ValueError("unknown or duplicate agency external ID")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("missing Account name")
        result[code] = name
    return result


def preview(registry, digest, baseline_rows, current_rows):
    baseline = index_export(baseline_rows, registry)
    current = index_export(current_rows, registry)
    decisions = []
    for code, agency in sorted(registry.items()):
        desired = agency["agency_name"]
        prior = baseline.get(code)
        observed = current.get(code)
        if observed == desired:
            action = "matched"
        elif prior is None and observed is None:
            action = "propose_create"
        elif prior is not None and observed == prior:
            action = "propose_rename"
        else:
            action = "review_conflict"
        decisions.append(
            {
                "external_id": code,
                "baseline_name": prior,
                "current_name": observed,
                "treasury_name": desired,
                "decision": action,
            }
        )
    return {"source_sha256": digest, "accounts": decisions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "current"):
        parser.add_argument(f"--{name}", type=Path, default=ROOT / f"{name}.json")
    args = parser.parse_args()
    registry, digest = load_registry(AGENCIES / "data")
    report = preview(
        registry, digest, decode(args.baseline.read_bytes()), decode(args.current.read_bytes())
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
