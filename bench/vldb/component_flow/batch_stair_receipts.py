"""Check every waiting decision and retain finite costs separately from limits."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch import Oracle, direct
from .batch_cap_verify import run
from .batch_padding import width
from .batch_receipts import ROOT, check, encode, total
from .batch_scalar import TARGET
from .batch_scalar_receipts import replay as previous
from .batch_sponsor import theorem
from .batch_stair import LENGTHS, margin, replies, sample
from .validate import prove

PREVIOUS = "88e7d75e7003197bd3ef24acba99e6dac5cd0d64265e7e748efb67fe85d32a86"
TRACE = "batch-stair.jsonl.gz"
SUMMARY = "batch-stair-summary.json"


def grid():
    for h in range(1, 17):
        for k in range(1, 17):
            for d in range(1, h + 1):
                key = h, k, d
                _, _, low, high, _ = width(*key)
                if theorem(*key):
                    low = high
                if h == d + 3 and h >= 6 and k == 2:
                    prove(low == TARGET, "wrong scalar lower bound")
                    high = TARGET
                if low != high:
                    prove(key == (4, 3, 2), "unexpected gap")
                    prove((low, high) == (Fraction(13, 6), Fraction(24, 11)), "wrong old gap")
                yield encode(("price", key, (low, high)))


def generate():
    yield from grid()
    for lengths in LENGTHS:
        yield encode(("margin", lengths, [margin(*lengths, s) for s in range(14)]))
    for q in (1, 2, 4):
        seen = {}
        for choice in replies():
            base, data, cuts, comparison, prices = sample(q, choice)
            predicted, expected, adjusted = prices
            for i, end in enumerate((0, *cuts)):
                prefix = data.fixed, data.primary[:end], base.ready[:end + 1]
                prove(seen.setdefault(cuts[:i], prefix) == prefix, "future-dependent exposure")
            optimum, actual = run(base, base.augment(2), data, cuts)
            exhibited = direct(base, data, comparison)
            prove(exhibited == Oracle(base, data).cost(comparison) == expected, "comparison arithmetic")
            prove(actual == predicted, "learner arithmetic")
            prove(not exhibited.supported and optimum.total <= exhibited.total, "invalid comparison")
            yield encode(("scan", (q, *choice), (actual, exhibited, optimum, adjusted)))
        yield encode(("history", q, len(seen)))


def summarize(lines):
    past = previous(full=False)
    prove(past["ordered_sha256"] == PREVIOUS, "prior receipt")
    prove(past["minimax"]["open"] == len(past["failed_extrapolations"]) == 1, "prior failures")
    counts, status, scans = Counter(), Counter(), {}
    margins = {}
    digest = hashlib.sha256()
    for line in lines:
        digest.update(line)
        arm, key, row = json.loads(line)
        counts[arm] += 1
        if arm == "price":
            status["old" if row[0] == row[1] else "new"] += 1
        elif arm == "margin":
            prove((min(row) < 0) == (key[1] == key[2]), "unequal-length obstruction")
            margins["/".join(map(str, key))] = row
        elif arm == "history":
            scans[str(key)]["distinct_histories"] = row
        elif arm == "scan":
            scale = scans.setdefault(str(key[0]), Counter())
            actual, exhibited, reference = map(total, row[:3])
            scale["bills"] += 3
            scale["interior_empties"] += key[4] > 2
            scale["cross_end"] += key[-1]
            scale["matched" if exhibited == reference else "costlier"] += 1
            scale["below_limit" if 11 * actual < 24 * reference else "at_or_above_limit"] += 1
            prove(row[3] >= 0, "negative leading margin")
        else:
            raise ValueError("unknown record type")
    prove(status == {"old": 2175, "new": 1}, "missed label")
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        previous=PREVIOUS,
        records=counts,
        exact=status,
        finite_by_q=scans,
        scaled_margins=margins,
    )


def replay(root=ROOT, full=True):
    with gzip.open(root / TRACE, "rb") as fh:
        report = summarize(check(fh, generate()) if full else fh)
    prove((root / SUMMARY).read_bytes() == encode(report, False), "different summary")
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
    parser.add_argument("mode", choices=("write", "replay", "verify"))
    parser.add_argument("root", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "write":
        if not args.root:
            parser.error("choose a fresh output directory")
        summary = publish(args.root)
    else:
        summary = replay(args.root or ROOT, args.mode == "replay")
    print(summary["ordered_sha256"], dict(summary["records"]))
