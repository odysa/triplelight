"""Verify and regenerate the causal lower and upper calculations."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch_padding import crossings, deliberate, width
from .batch_padding_cases import partitions, scans
from .batch_receipts import ROOT, check, encode, total
from .validate import prove

TRACE = "batch-padding.jsonl.gz"
SUMMARY = "batch-padding-summary.json"


def generate():
    for h in range(1, 17):
        for k in range(1, 17):
            for d in range(1, h + 1):
                yield encode(("width", (h, k, d), width(h, k, d)))
                rule = deliberate(h, k, d)
                if rule is None:
                    continue
                for cases in crossings, scans:
                    for row in cases(h, k, d, *rule):
                        yield encode(row)
    for row in partitions():
        yield encode(row)


def summarize(lines):
    old = json.loads((ROOT / "batch-edge-summary.json").read_text())
    previous = {
        key: Fraction(gap)
        for gap, keys in old["open_bound_differences"].items()
        for key in keys
    }
    prove(old["cell_order"] == "h/k/d" and len(previous) == 81, "wrong grid")
    digest = hashlib.sha256()
    counts = Counter()
    bounds = Counter()
    checks = Counter()
    comparisons = Counter()
    unresolved = {}
    changed = []
    for line in lines:
        digest.update(line)
        family, key, result = json.loads(line)
        counts[family] += 1
        if family == "width":
            name = "/".join(map(str, key))
            before, old_cap, after, cap = map(Fraction, result[:4])
            prove(old_cap - before == previous.pop(name, 0), "previous price mismatch")
            prove(before <= after <= cap <= old_cap, "impossible width")
            if result[4]:
                checks["composition_counts"] += result[4]
                checks["deliberate_cells"] += 1
            if before == old_cap:
                bounds["prior_exact"] += 1
            elif after == cap:
                changed.append(name)
                bounds["padded" if result[4] else "color"] += 1
            else:
                unresolved.setdefault(str(cap - after), []).append(name)
                bounds["open"] += 1
        elif family == "crossing":
            checks["active_subsets"] += result[3]
        elif family == "colors":
            checks["direct_bills"] += 3
            comparisons["pure_optimal" if total(result[-2]) == total(result[-1]) else "pure_more"] += 1
        elif family in ("shift", "separated"):
            checks["direct_bills"] += 4
            a, b = map(total, result[-2:])
            comparisons[family + ("_costlier" if b > a else "_cheaper" if b < a else "_tied")] += 1
        else:
            raise ValueError("unknown family")
    prove(not previous, "missing old gaps")
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        records=counts,
        minimax=bounds,
        checks=checks,
        comparison=comparisons,
        cell_order="h/k/d",
        new_equalities=changed,
        open_bound_differences=unresolved,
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
