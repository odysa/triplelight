"""Full capacity-grid check and waiting-response witness archive."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch_edge import prices
from .batch_padding import width
from .batch_receipts import ROOT, check, encode, total
from .batch_sponsor import contingent, geometry, theorem
from .batch_sponsor_cases import scans
from .validate import prove

TRACE = "batch-sponsor.jsonl.gz"
SUMMARY = "batch-sponsor-summary.json"


def generate():
    for h in range(1, 17):
        for k in range(1, 17):
            for d in range(1, h + 1):
                key = h, k, d
                _, _, lower, upper, _ = width(*key)
                costs = prices(*key) if min(k, d) >= 2 else {}
                strict = "coupled" in costs and costs["coupled"] > max(costs["ordinary"], costs["boundary"])
                prove(strict or not theorem(*key), "claim omitted")
                yield encode(("price", key, (lower, upper, strict)))
                if not strict:
                    continue
                yield encode(("replies", key, contingent(*key)))
                for cuts, sites in geometry(h, d):
                    yield encode(("prefix", (*key, *cuts), sites))
                if h <= 7:
                    for row in scans(*key):
                        yield encode(row)


def summarize(lines):
    prior = json.loads((ROOT / "batch-padding-summary.json").read_text())
    previous = {
        cell: Fraction(value)
        for value, cells in prior["open_bound_differences"].items()
        for cell in cells
    }
    edge = json.loads((ROOT / "batch-edge-summary.json").read_text())
    strict = set(edge["coupled_strict"])
    prove(len(strict) == 38 and len(previous) == 36, "old prices")
    digest = hashlib.sha256()
    counts, status, checks = Counter(), Counter(), Counter()
    residual = {}
    failures = []
    promoted = []
    for line in lines:
        digest.update(line)
        arm, key, row = json.loads(line)
        name = "/".join(map(str, key[:3]))
        counts[arm] += 1
        if arm == "price":
            low, high = map(Fraction, row[:2])
            prove(high - low == previous.pop(name, 0), "old width gap")
            prove(row[-1] == (name in strict), "coupled status mismatch")
            if low == high:
                status["previous"] += 1
            elif theorem(*key):
                prove(high == prices(*key)["coupled"], "wrong saturation price")
                status["new"] += 1
                promoted.append(name)
            else:
                status["open"] += 1
                residual.setdefault(str(high - low), []).append(name)
        elif arm == "replies":
            strict.remove(name)
            target, early, wait, floor = map(Fraction, row[:4])
            for _, n, below in row[4]:
                checks.update(post_drop_compositions=n, weaker_compositions=below)
            if floor < target:
                failures.append((name, str(target), str(early), str(wait), str(floor)))
            prove((floor == target) == theorem(*key), "different sharp regime in census")
        elif arm == "scan":
            checks["direct_bills"] += 3
            checks["cross_end"] += key[-1] > 0
            checks["optimal" if total(row[0]) == total(row[1]) else "costlier"] += 1
        elif arm != "prefix":
            raise ValueError("unknown arm")
    prove(not previous and not strict, "missing prior cell")
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        records=counts,
        minimax=status,
        checks=checks,
        cell_order="h/k/d",
        new_equalities=promoted,
        weaker_cell_target_initial_wait_floor=failures,
        open_bound_differences=residual,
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
