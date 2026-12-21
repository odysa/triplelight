"""Freeze, collect, replay and summarize finite gap checks.

Run from the repository root with python3 -B -m bench.vldb.component_flow.experiment.
Inputs are synthetic. Measurements are logical request counts.
"""

import argparse
import gzip
import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from . import cases, model, validate

HERE = Path(__file__).parent
SCHEMA = 1
SOURCES = ("cases.py", "experiment.py", "model.py", "oracle.py", "validate.py")


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def identify(instance, family, sizes):
    return [family, instance.primary, instance.fixed, sizes]


def prefixes():
    for family, instance, selected in cases.cases():
        groups = cases.groupings(family, instance, selected)
        yield family, instance, groups


def registration():
    counts = Counter()
    comparisons = Counter()
    digest = sha256()
    for family, instance, groups in prefixes():
        digest.update(encoded(identify(instance, family, groups)))
        counts[family] += 1
        comparisons[family] += len(groups)
    return {
        "schema": SCHEMA,
        "inputs_sha256": digest.hexdigest(),
        "sources": {name: sha256((HERE / name).read_bytes()).hexdigest() for name in SOURCES},
        "instances": counts,
        "matched_cyclic_pairs": comparisons,
        "controls": [
            "source-order scalar",
            "source-order first miss",
            "persistent scalar",
            "persistent aligned",
        ],
        "skip_p": ["0", "1", "1/(k+1)", "theorem"],
        "comparators": ["clipped", "whole"],
        "raw_schema": [
            "first_support",
            "reset_scalar",
            "reset_aligned",
            "clipped",
            "whole",
            "expected_cost_strings",
            "matched_cyclic_pairs",
        ],
        "trace_schema": ["primary_seeks", "spoke_requests", "centers"],
    }


def trace(result):
    return [result.primary, result.fixed, result.visits]


def check(family, instance, groups):
    hit = next((x for x in instance.centers() if all(x in row for row in instance.fixed)), None)
    singleton = (1,) * len(instance.fixed)
    count = model.sweep(instance, singleton, scalar=True, reset=True)
    reset = model.sweep(instance, singleton, reset=True)
    validate.prove(count.hit == reset.hit == hit, "reset support")
    small = family == "exhaustive"
    if hit is None:
        relaxed, strict = validate.comparator(instance, small)
        stochastic = validate.stochastic(instance, small, relaxed)
        validate.prove(strict <= reset.cost, "whole lower bound")
    else:
        relaxed = strict = None
        stochastic = []
    records = []
    for sizes in groups:
        scalar, aligned = validate.deterministic(instance, sizes, hit, relaxed, strict)
        if hit is None:
            validate.formula(family, instance, sizes, relaxed, strict, reset, aligned)
        records.append([trace(scalar), trace(aligned)])
    return [hit, trace(count), trace(reset), relaxed, strict, list(map(str, stochastic)), records]


def stat(summary, label, left, right):
    gap = left - right
    result = summary.setdefault(
        label, {"better": 0, "equal": 0, "worse": 0, "worst": Fraction(0), "best": None}
    )
    key = "better" if gap < 0 else "worse" if gap > 0 else "equal"
    result[key] += 1
    ratio = Fraction(left, right)
    result["worst"] = max(result["worst"], ratio)
    result["best"] = min(result["best"], ratio) if result["best"] is not None else ratio


def cost(record):
    return sum(record[0]) + sum(record[1])


def record(summary, family, instance, groups, row):
    hit, count, reset, relaxed, strict, expected, pairs = row
    part = summary.setdefault(family, {"instances": 0, "empty": 0, "groups": 0, "prices": {}})
    part["instances"] += 1
    part["empty"] += int(hit is None)
    part["groups"] += len(groups)
    operations = part.setdefault("operations", {})

    def bill(name, item):
        total = operations.setdefault(name, {"primary": 0, "fixed": 0, "centers": 0})
        total["primary"] += sum(item[0])
        total["fixed"] += sum(item[1])
        total["centers"] += item[2]

    bill("reset_scalar", count)
    bill("first_miss", reset)
    prices = part["prices"]
    stat(prices, "first_miss_vs_reset_counts", cost(reset), cost(count))
    if hit is None:
        full, always, base, safe = map(Fraction, expected)
        stat(prices, "first_miss_vs_clipped", cost(reset), relaxed)
        stat(prices, "whole_vs_clipped", strict, relaxed)
        stat(prices, "safe_vs_full", safe, full)
        stat(prices, "safe_vs_base", safe, base)
        stat(prices, "safe_vs_always", safe, always)
        stat(prices, "safe_vs_first_miss", safe, cost(reset))
        for name, value in zip(("full", "always", "base", "safe"), (full, always, base, safe)):
            stat(prices, name + "_vs_clipped", value, relaxed)
        n, k = len(instance.primary), len(instance.fixed)
        stat(prices, "safe_vs_bound", safe, model.ratio(n, k) * relaxed)
    for scalar, aligned in pairs:
        bill("matched_scalar", scalar)
        bill("matched_aligned", aligned)
        stat(prices, "cyclic_vs_matched", cost(aligned), cost(scalar))
        stat(prices, "cyclic_vs_first_miss", cost(aligned), cost(reset))
        if hit is None:
            stat(prices, "cyclic_vs_clipped", cost(aligned), relaxed)


def process(plan, raw, mode):
    if json.loads(plan.read_text()) != registration():
        raise ValueError("registration differs")
    result = {}
    h = sha256()
    writing = mode == "run"
    with raw.open("xb" if writing else "rb") as stream:
        with gzip.GzipFile(fileobj=stream, filename="", mode="wb" if writing else "rb", mtime=0) as lines:
            for index, (family, instance, groups) in enumerate(prefixes()):
                try:
                    if mode == "summarize":
                        payload = lines.readline()
                        row = json.loads(payload)
                    else:
                        row = check(family, instance, groups)
                        payload = encoded(row)
                        if writing:
                            lines.write(payload)
                        elif payload != lines.readline():
                            raise ValueError("record mismatch")
                    h.update(payload)
                    record(result, family, instance, groups, row)
                except Exception as exc:
                    raise ValueError(f"{family} input {index} failed") from exc
            if not writing and lines.readline():
                raise ValueError("extra result records")
    return {"schema": SCHEMA, "uncompressed_sha256": h.hexdigest(), "families": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "replay", "summarize"))
    parser.add_argument("registration", type=Path)
    parser.add_argument("raw", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "plan":
        with args.registration.open("x") as f:
            print(json.dumps(registration(), indent=2, sort_keys=True), file=f)
        return
    if args.raw is None:
        parser.error("raw file required")
    result = process(args.registration, args.raw, args.mode)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
