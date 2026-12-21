"""Test the earlier size inequalities against newly measured, independently computed counts."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, calibration, report
from .capture import ORDER, canonical
from audit_pack import LIMITS, parse, require
from prepare import digest

PIN = "ae6d64a0628c35f1cdb57347ce102b5c9a0fbfd83dffd43ee547c81616907f3c"
CROSSINGS = "bb0aa4451cd8961c62e25d3249c9b43a1040ee19921ae528ebedc13014d81b34"


def load_bounds(path):
    raw = path.read_bytes()
    require(digest(raw) == PIN, "wrong earlier commitment")
    rows = parse(raw)
    _, exact, lower, _ = report.anchors()
    require(not rows["violations"] and rows["items"].keys() == set(ORDER) - exact.keys() - lower,
            "unexpected unanchored set")
    sizes = {k: v["bounds"]["best"] for k, v in rows["items"].items()}
    over = [k for k, n in sizes.items() if n > LIMITS["max_rows"]]
    require(digest(canonical(sorted(over))) == CROSSINGS, "different implied exclusions")
    return sizes


def assess(bounds, exact):
    totals, differences = Counter(), []
    for k, lower in sorted(bounds.items()):
        require(type(lower) is int and lower >= 0, "invalid earlier lower bound")
        totals["originally_unanchored"] += 1
        totals["positive"] += lower > 0
        totals["above"] += lower > LIMITS["max_rows"]
        if k not in exact:
            continue
        observed = exact[k]
        require(type(observed) is int and observed >= 0, "invalid independent size")
        totals["new_exact"] += 1
        totals["positive_checked"] += lower > 0
        totals["positive_tight"] += lower == observed and lower > 0
        totals["above_checked"] += lower > LIMITS["max_rows"]
        totals["new_exclusion"] += lower <= LIMITS["max_rows"] < observed
        totals["unknown_to_empty"] += observed == lower == 0
        if lower > observed:
            differences.append((k, lower, observed))
    return dict(totals=totals, disagreements=len(differences),
                disagreements_sha256=digest(canonical(differences)))


def audit(folder, private, *, include_diagnostic=False):
    exact = calibration.counts(folder, include_diagnostic=include_diagnostic)
    earlier = load_bounds(private)
    groups = {f: assess({k: n for k, n in earlier.items() if k.startswith(f + "/")}, exact)
              for f in acquire.plan.FAMILIES}
    return dict(format="wd-direct-inequalities-v1", earlier_sha256=PIN, include_diagnostic=include_diagnostic,
                measured_sha256=digest(canonical(exact)), families=groups, corpus=assess(earlier, exact))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--include-diagnostic", action="store_true")
    args = parser.parse_args()
    data = audit(args.folder, args.private, include_diagnostic=args.include_diagnostic)
    print(json.dumps(data, sort_keys=True, indent=2))
    raise SystemExit(int(bool(data["corpus"]["disagreements"])))
