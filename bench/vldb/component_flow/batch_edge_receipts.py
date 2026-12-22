"""Regenerate the exact boundary prices, geometries and posting examples."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch_edge import bounds, prices, profiles
from .batch_edge_cases import trials
from .batch_receipts import ROOT, check, encode, total
from .validate import prove

TRACE = "batch-edge.jsonl.gz"
SUMMARY = "batch-edge-summary.json"


def generate():
    for h in range(1, 17):
        for k in range(1, 17):
            for d in range(1, h + 1):
                yield encode(("bounds", (h, k, d), bounds(h, k, d)))
    for cases in profiles, trials:
        for row in cases():
            yield encode(row)


def summarize(lines):
    source = json.loads((ROOT / "batch-cap-discrete.json").read_text())
    pending = {tuple(key): Fraction(gap) for key, gap in source["open_bound_differences"]}
    digest = hashlib.sha256()
    counts = Counter()
    shapes = Counter()
    results = Counter()
    scans = Counter()
    adverse = []
    open_cells = []
    for line in lines:
        digest.update(line)
        arm, key, data = json.loads(line)
        counts[arm] += 1
        if arm == "profile":
            _, lengths, targets, left, right = data
            shapes.update(intervals=lengths, targets=len(targets), earlier=left, later=right)
        elif arm == "bounds":
            lower, old, new = map(Fraction, data[:3])
            direct, predicted = data[3:]
            prove(old - lower == pending.pop(tuple(key), 0), "previous minimax discrepancy")
            if old == lower:
                results["previously_equal"] += 1
            elif new == lower:
                results["new_equalities"] += 1
            else:
                results["narrower" if new < old else "unchanged"] += 1
                open_cells.append([key, str(new - lower)])
            if predicted:
                results["sufficient_condition"] += 1
            if "coupled" in direct:
                regular = max(Fraction(direct[name]) for name in ("ordinary", "boundary"))
                if Fraction(direct["coupled"]) > regular:
                    adverse.append(key)
        else:
            _, n, optimum, comparison, actual = data
            for cost in (optimum, comparison, actual):
                prove(not cost[2] and cost[0] >= n, "inconsistent support or startup")
            scans["direct_bills"] += 3
            scans["aligned_optimal" if total(optimum) == total(comparison) else "aligned_costlier"] += 1
            if arm == "coupled":
                p = prices(*key[:3])
                if total(actual) > total(optimum) * max(p["ordinary"], p["boundary"]):
                    scans["finite_coupling_necessary"] += 1
    prove(not pending, "missing previous bound")
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        records=counts,
        geometry=shapes,
        minimax=results,
        coupled_strict=adverse,
        open_bound_differences=open_cells,
        checks=scans,
    )


def replay(root=ROOT, full=True):
    with gzip.open(root / TRACE, "rb") as fh:
        report = summarize(check(fh, generate()) if full else fh)
    prove((root / SUMMARY).read_bytes() == encode(report, False), "changed summary")
    return report


def publish(root):
    root.mkdir(mode=0o700)
    with (root / TRACE).open("xb") as fh:
        with gzip.GzipFile(fileobj=fh, mode="wb", filename="", mtime=0) as stream:
            for line in generate():
                stream.write(line)
    with gzip.open(root / TRACE, "rb") as fh:
        report = summarize(fh)
    (root / SUMMARY).write_bytes(encode(report, False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify", "replay"))
    parser.add_argument("root", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "write":
        if not args.root:
            parser.error("supply a new output directory")
        summary = publish(args.root)
    else:
        summary = replay(args.root or ROOT, args.mode == "replay")
    print(summary["ordered_sha256"], dict(summary["records"]))
