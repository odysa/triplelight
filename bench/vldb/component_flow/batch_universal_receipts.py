"""Regenerate the unrestricted price panel, keeping the finite grid separate."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch_receipts import ROOT, check, compare, encode, total
from .batch_stair_receipts import TRACE as EARLIER
from .batch_universal_cases import NAMES, scans
from .batch_universal_checks import audit, bands
from .validate import prove

TRACE = "batch-universal.jsonl.gz"
SUMMARY = "batch-universal-summary.json"
PREVIOUS = "fa2c5e4d3cbaa6b45bc72410f6d980a8e209207b5d88b2b2ae61fb2ed5a8c026"


def grid():
    for h in range(1, 97):
        for k in range(1, 33):
            for d in range(1, h + 1):
                yield h, k, d
    yield 104, 2, 24
    yield 134, 2, 30


def generate():
    for key in grid():
        choice, responses = audit(*key)
        yield encode(("grid" if key[0] <= 96 else "extra", key, (choice, responses)))
        for row in bands(*key, choice):
            yield encode(row)
    for h, d in ((8, 4), (34, 9)):
        for row in scans(h, 2, d):
            yield encode(row)


def old_prices():
    digest = hashlib.sha256()
    ledger = {}
    with gzip.open(ROOT / EARLIER, "rb") as fh:
        for line in fh:
            digest.update(line)
            arm, key, row = json.loads(line)
            if arm == "price":
                ledger[tuple(key)] = row[1]
    prove(digest.hexdigest() == PREVIOUS and len(ledger) == 2176, "earlier prices")
    return ledger


def summarize(lines):
    earlier = old_prices()
    keys = iter(grid())
    records, policies, checks = Counter(), Counter(), Counter()
    effects, examples = {}, {}
    digest = hashlib.sha256()
    for line in lines:
        digest.update(line)
        arm, key, row = json.loads(line)
        records[arm] += 1
        if arm in ("grid", "extra"):
            prove(next(keys, None) == tuple(key), "label drift")
            (price, rules, scalars, thresholds), replies = row
            checks["shifted_bounds"] += len(replies)
            if arm == "grid":
                policies["+".join(rules)] += 1
            else:
                examples["/".join(map(str, key))] = row[0]
            if tuple(key) in earlier:
                prove(Fraction(earlier.pop(tuple(key))) == Fraction(price), "old price differs")
                checks["old"] += 1
            if rules == ["onset"] and scalars >= 2:
                checks["earlier_required"] += thresholds[0] > key[2]
                checks["intervals"] += 1
        elif arm == "band":
            checks["crossings"] += row[-1]
        elif arm == "late":
            prove(Fraction(row[1]) > Fraction(row[2]), "missing late loss")
        elif arm == "cuts":
            checks["exact_differs"] += row["exact"] != row["low"]
            checks["endpoints_differ"] += row["low"] != row["high"]
        elif arm == "scan":
            ref, exhibit, bills = row
            checks["optimal" if total(ref) == total(exhibit) else "costlier"] += 1
            checks["direct_bills"] += 2 + len(NAMES)
            for candidate in ("low", "high"):
                for control in ("largest", "exact"):
                    compare(effects, f"{candidate}/{control}/{key[-1]}", total(bills[candidate]), total(bills[control]))
        else:
            raise ValueError("unknown record")
    prove(not earlier and next(keys, None) is None, "missing grid labels")
    prove(checks["intervals"] == records["late"], "missing late threshold")
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        previous=PREVIOUS,
        records=records,
        grid_policies=policies,
        examples=examples,
        checks=checks,
        paired_by_candidate_control_target=effects,
    )


def replay(root=ROOT, full=True):
    with gzip.open(root / TRACE, "rb") as fh:
        report = summarize(check(fh, generate()) if full else fh)
    prove((root / SUMMARY).read_bytes() == encode(report, False), "summary drift")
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
            parser.error("choose a fresh output directory")
        summary = publish(args.root)
    else:
        summary = replay(args.root or ROOT, args.mode == "replay")
    print(summary["ordered_sha256"], dict(summary["records"]))
