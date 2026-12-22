"""Write, verify or regenerate the registered mathematical panel."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from fractions import Fraction
from itertools import zip_longest
from pathlib import Path

from .batch_verify import panel
from .validate import prove

ROOT = Path(__file__).resolve().parents[2] / "results/runtime-accounting/flow"
TRACE = "batch.jsonl.gz"
SUMMARY = "batch-summary.json"


def encode(row, compact=True):
    options = dict(separators=(",", ":")) if compact else dict(indent=2)
    return (json.dumps(row, sort_keys=True, default=str, **options) + "\n").encode()


def total(bill):
    a, b, supported = bill
    prove(type(a) is int and a >= 1 and type(b) is int and b >= 0, "invalid request charges")
    prove(type(supported) is bool, "invalid support")
    return a + b


def compare(tally, label, cost, control):
    counter = tally.setdefault(label, dict(lower=0, tied=0, higher=0))
    counter["lower" if cost < control else "higher" if cost > control else "tied"] += 1


def maximum(tally, label, cost, reference, key):
    ratio = Fraction(cost, reference)
    if label not in tally or ratio > Fraction(tally[label][0]):
        tally[label] = [str(ratio), key]


def score(summary, group, key, row):
    best = row["optimum"][1]
    supported = best[-1]
    reference = total(best)
    name = f"{group}/{'positive' if supported else 'negative'}"
    tally = summary.setdefault(name, dict(cases=0, direct=0))
    tally["cases"] += 1
    alternatives = row.get("all", [])
    tally["direct"] += len(alternatives)
    bills = [row["single"], row["greedy"], *row.get("phases", ())]
    bills += [bill for _, bill in alternatives]
    prove(all(b[-1] == supported and total(b) >= reference for b in bills), "inconsistent optimum")
    if alternatives:
        prove(min(total(b) for _, b in alternatives) == reference, "enumerated minimum differs")
    greedy = total(row["greedy"])
    single = total(row["single"])
    compare(tally, "greedy_vs_single", greedy, single)
    maximum(tally, "greedy", greedy, reference, key)
    maximum(tally, "single", single, reference, key)
    if "phases" in row:
        phases = row["phases"]
        mean = Fraction(sum(map(total, phases)), len(phases))
        compare(tally, "phase_vs_greedy", mean, greedy)
        maximum(tally, "phase", mean, reference, key)
    if group == "opponent":
        maximum(tally, "attacked", total(key[-1]), reference, key)


def summarize(lines):
    digest = hashlib.sha256()
    populations = Counter()
    summary, prices, early = {}, [], []
    for line in lines:
        digest.update(line)
        group, key, row = json.loads(line)
        populations[group] += 1
        if group == "limit":
            prices.append([key, row])
        elif group == "early":
            a, b, mass, ratio = row
            score(summary, "late", key, a)
            score(summary, "early", key, b)
            early.append([key, mass, ratio])
        else:
            score(summary, group, key, row)
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        populations=populations,
        statistics=summary,
        limiting_prices=prices,
        positive_games=early,
    )


def regenerate():
    for entry in panel():
        yield encode(entry)


def write(root):
    root.mkdir(mode=0o700)
    with (root / TRACE).open("xb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as stream:
            for line in regenerate():
                stream.write(line)
    with gzip.open(root / TRACE, "rb") as stream:
        report = summarize(stream)
    (root / SUMMARY).write_bytes(encode(report, False))
    return report


def check(expected, actual):
    for i, (a, b) in enumerate(zip_longest(expected, actual), 1):
        prove(a == b, f"changed trial at line {i}")
        yield a


def replay(root, full):
    with gzip.open(root / TRACE, "rb") as stream:
        report = summarize(check(stream, regenerate()) if full else stream)
    prove((root / SUMMARY).read_bytes() == encode(report, False), "changed summary")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify", "replay"))
    parser.add_argument("root", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "write":
        if args.root is None:
            parser.error("supply a new output directory")
        report = write(args.root)
    else:
        report = replay(args.root or ROOT, args.mode == "replay")
    print(report["ordered_sha256"], dict(report["populations"]))
