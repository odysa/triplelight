"""Registered follow-up against the immutable V20 stream and new witnesses."""

import argparse
import gzip
import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path

from . import experiment, minimax, model, whole
from .validate import coin_tree, prove

HERE = Path(__file__).parent
BEFORE_SHA = "db0d44047f1468c002a3da91aa6d8170d795b9148952bb39a1ed1ce4d01a67b4"
SOURCES = ("whole.py", "minimax.py", "refine.py")


def arm(instance):
    n, k = len(instance.primary), len(instance.fixed)
    if n == 1 or k == 1:
        family = "single_dimension"
    elif n == 2:
        family = "two_primaries"
    elif k == 2:
        family = "two_spokes"
    else:
        family = "other"
    p, r = minimax.policy(n, k)
    return family, n, k, p, r


def registration():
    counts = Counter()
    h = sha256()
    for name, length, instance in minimax.examples():
        counts[name] += 1
        h.update(experiment.encoded([name, length, instance.primary, instance.fixed]))
    return {
        "schema": 1,
        "before_sources": experiment.registration()["sources"],
        "before_sha256": BEFORE_SHA,
        "before_instances": 48312,
        "sources": {name: sha256((HERE / name).read_bytes()).hexdigest() for name in SOURCES},
        "new_instances": counts,
        "new_inputs_sha256": h.hexdigest(),
        "old_row_schema": ["clipped", "whole", "new_expected_cost"],
        "positive_row": None,
        "new_row_schema": ["clipped", "whole", "cost_strings", "limit_strings"],
        "new_controls": ["0", "1/3", "1/2", "1", "V20", "V21"],
    }


def check(instance):
    a, b = whole.both(instance)
    prove(a <= b <= a * whole.ratio(len(instance.primary), len(instance.fixed)), "whole price")
    return a, b


def inherited(before, component, instance, summary):
    hit = before[0]
    setting, n, k, p, r = arm(instance)
    summary.setdefault("counts", Counter())[setting] += 1
    if hit is not None:
        try:
            whole.both(instance)
        except ValueError as exc:
            if str(exc) != "supported primary center":
                raise
        else:
            raise ValueError("missed support")
        return None
    a, b = check(instance)
    prove([a, b] == before[3:5], "forward costs disagree with archived oracles")
    paid = model.expected(instance, p)
    prove(paid <= a * r, "new ratio")
    if component == "exhaustive":
        prove(coin_tree(instance, p) == paid, "coin branching")
    prior = Fraction(before[5][-1])
    for name in (setting, "all"):
        prices = summary.setdefault("prices", {}).setdefault(name, {})
        experiment.stat(prices, "new_vs_old", paid, prior)
        experiment.stat(prices, "new_vs_full", paid, Fraction(before[5][0]))
        experiment.stat(prices, "new_vs_bound", paid, a * r)
        experiment.stat(prices, "whole_vs_clipped", b, a)
        experiment.stat(prices, "whole_vs_bound", b, a * whole.ratio(n, k))
    return [a, b, str(paid)]


def adversary(name, length, instance, summary):
    setting, n, k, p, r = arm(instance)
    a, b = check(instance)
    costs = []
    limits = []
    for q in (Fraction(0), Fraction(1, 3), Fraction(1, 2), Fraction(1), model.probability(n, k), p):
        exact, base, strict, limit = minimax.formulas(name, n, k, length, q)
        paid = model.expected(instance, q)
        prove(a <= base and (strict is None or strict == b), "adversarial baseline")
        prove(paid == exact, "adversarial online price")
        costs.append(paid)
        limits.append(limit)
    prove(costs[-1] <= a * r, "adversarial upper")
    if (
        (name == "single" and k > 2)
        or (name == "owners" and (n == 2 or k == 2))
        or name in ("sponsor", "repeat")
    ):
        prove(limits[-1] == r, "matching limiting ratio")
    if name == "owners":
        prove(whole.ratio(n, k) == Fraction(2 * n + 2, n + 2), "clipping limit")
    prices = summary.setdefault("adversaries", {}).setdefault(name, {})
    experiment.stat(prices, "new_vs_old", costs[-1], costs[-2])
    experiment.stat(prices, "new_vs_bound", costs[-1], a * r)
    experiment.stat(prices, "whole_vs_bound", b, a * whole.ratio(n, k))
    return [a, b, list(map(str, costs)), list(map(str, limits))]


def rows(before, summary):
    h = sha256()
    with gzip.open(before, "rb") as archived:
        for i, (entry, line) in enumerate(zip_longest(experiment.prefixes(), archived)):
            try:
                family, instance, _ = entry
                h.update(line)
                yield inherited(json.loads(line), family, instance, summary)
            except Exception as exc:
                raise ValueError(f"V20 row {i} failed") from exc
    prove(h.hexdigest() == BEFORE_SHA, "archive changed")
    for i, (name, length, instance) in enumerate(minimax.examples()):
        try:
            yield adversary(name, length, instance, summary)
        except Exception as exc:
            raise ValueError(f"{name} row {i} failed") from exc


def process(mode, plan, before, raw):
    writing = mode == "run"
    prove(registration() == json.loads(plan.read_bytes()), "registration differs")
    h = sha256()
    summary = {"schema": 1}
    with raw.open("xb" if writing else "rb") as stream:
        with gzip.GzipFile(fileobj=stream, filename="", mode="wb" if writing else "rb", mtime=0) as f:
            for value in rows(before, summary):
                line = experiment.encoded(value)
                h.update(line)
                if writing:
                    f.write(line)
                else:
                    prove(f.readline() == line, "replay mismatch")
            if not writing:
                prove(not f.readline(), "extra lines")
    summary["uncompressed_sha256"] = h.hexdigest()
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "replay"))
    parser.add_argument("plan", type=Path)
    parser.add_argument("before", type=Path, nargs="?")
    parser.add_argument("raw", type=Path, nargs="?")
    args = parser.parse_args()
    if args.mode == "plan":
        with args.plan.open("x") as f:
            print(json.dumps(registration(), indent=2, sort_keys=True), file=f)
        return
    if args.before is None or args.raw is None:
        parser.error("archive and new stream required")
    result = process(args.mode, args.plan, args.before, args.raw)
    print(json.dumps(result, sort_keys=True, indent=2, default=str))


if __name__ == "__main__":
    main()
