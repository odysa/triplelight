"""Join independently acquired HDT cardinalities to a prior private OPTIONAL reference."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, comparison, followup
from .calibration import counts
from .capture import canonical
from audit_pack import parse, require
from factor_scope import mirror
from prepare import digest

PIN = "887e3837c0b7bcfd532a86c2171be765cd9ab8b4320ccf3dc828fb4fec2723f7"
PUBLIC = "989817dccd9da80ffe680d7af27dc2d6b42303006bde1d64b482cd793ed41b85"


def scalar(n):
    entry = dict(type="literal", value=str(n), datatype="http://www.w3.org/2001/XMLSchema#integer")
    body = dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=entry)]))
    # The prior factor study signs a sorted, indented JSON document.
    return digest((json.dumps(body, sort_keys=True, indent=2) + "\n").encode())


def audit(source, folder, private, *, include_diagnostic=False):
    # Complete the frozen capture and verify its controls before opening any prior labels.
    checked = counts(folder, include_diagnostic=include_diagnostic)
    receipt, stages = comparison.collect(folder, acquire.registration())
    if include_diagnostic:
        stages["diagnostic"] = followup.read(folder, folder)
    methods = comparison.combine(stages)[0]
    cases = acquire.plan.selected(source)
    raw = private.read_bytes()
    require(digest(raw) == PIN, "changed prior receipt")
    records = parse(raw)["cases"]
    require(len(records) == 47 and len({item["key"] for item in records}) == 47, "wrong OPTIONAL set")
    tiers = Counter(item["tier"] for item in records)
    require(tiers == dict(typed=26, blank=3, native=11, open=7), "changed pressure strata")
    methods_checked, totals, missing = Counter(), Counter(), Counter()
    coverage = {name: Counter() for name in tiers}
    differences = []
    for row in records:
        key = row["key"]
        case = cases[key]
        require(case.category == "opts" and row["query"] == digest(case.query)
                and row["count_mirror"] == digest(mirror(case.query)) and row["rank"] == case.rank,
                "misaligned OPT source")
        n = row["count"]
        require(row["status"] == "ok" and type(n) is int and n >= 0 and row["scalar"] == scalar(n),
                "invalid prior scalar")
        if key not in checked:
            status = "unresolved"
            latest = stages["join"].get(key, stages["scan"][key])
            missing[stages.get("diagnostic", {}).get(key, latest)["status"]] += 1
        elif checked[key] == n:
            status = "agreement"
            methods_checked[methods[key][0]] += 1
        else:
            status = "different"
            differences.append((key, n, checked[key]))
        coverage[row["tier"]][status] += 1
        totals[status] += 1
    return dict(format="wd-optional-overlap-v1", capture=receipt, include_diagnostic=include_diagnostic,
                private_sha256=PIN,
                existing_summary_sha256=PUBLIC, total=len(records), outcomes=totals, by_tier=coverage,
                methods=methods_checked, unresolved=missing, disagreements_sha256=digest(canonical(differences)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("source", "folder", "private"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--include-diagnostic", action="store_true")
    args = parser.parse_args()
    results = audit(args.source, args.folder, args.private, include_diagnostic=args.include_diagnostic)
    print(json.dumps(results, indent=2, sort_keys=True))
    raise SystemExit(int(bool(results["outcomes"]["different"])))
