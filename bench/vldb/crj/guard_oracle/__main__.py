"""Measure finite guard models or verify a candidate's synthetic trace."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

from .cases import Truth, digest, schedule
from .comparator import compare, mutants, require, score
from .guards import POLICIES, run
from .offline import optimum

BUDGETS = (4, 8, 16, 32, 64, 256)
DEFAULT = 32


def inputs():
    cases = list(schedule())
    signature = digest([case.signature() for case in cases])
    return [Truth(case) for case in cases], signature


def trace(truths, signature, policy, budget):
    return dict(format="guard-trace-v1", schedule_sha256=signature, budget=budget, requests=[
        dict(key=t.case.key, frames=run(t.case, t.frames, policy, budget), bag_sha256=t.sha)
        for t in truths])


def facets(case):
    yield "stress" if case.key.startswith("absent-") else "initial"
    yield "arity_" + str(case.arity)
    yield case.scope
    yield "partial" if len(case.seeds) > 1 else "unit"
    yield "optional" if case.optional else "mandatory"
    if not case.key.startswith("all-"):
        yield case.key.partition("-")[0]


def evaluate(truths, signature, policy, budget, upper):
    proposed = trace(truths, signature, policy, budget)
    total = Counter()
    groups = defaultdict(Counter)
    calls = []
    for t, record, bound in zip(truths, proposed["requests"], upper, strict=True):
        cost = score(t, record, budget)
        require(cost["proved"] <= bound[budget], "exceeded per-request oracle")
        calls.append(cost["calls"])
        total.update(cost)
        if budget == DEFAULT:
            for label in facets(t.case):
                groups[label].update(cost)
    calls.sort()
    result = dict(trace_sha256=digest(proposed), total=total, maximum=max(calls),
                  quantiles={f"p{p}": calls[(len(calls)*p-1)//100] for p in (50, 95, 99)})
    if groups:
        result["facets"] = groups
    return result


def report(truths, signature):
    failures = Counter()
    upper = []
    reachable = 0
    for t in truths:
        failures.update(mutants(t))
        best, n = optimum(t, max(BUDGETS))
        upper.append(best)
        reachable += n
    policies = {}
    for policy in POLICIES:
        by_limit = {str(b): evaluate(truths, signature, policy, b, upper) for b in BUDGETS}
        coverage = [r["total"]["proved"] for r in by_limit.values()]
        require(sorted(coverage) == coverage, "larger budget reduced proof coverage")
        policies[policy] = by_limit
    return dict(format="guard-study-v1", schedule_sha256=signature,
                oracle_sha256=digest([(t.case.key, t.sha) for t in truths]),
                cases=len(truths), unsafe_cases=failures, policies=policies, reachable=reachable,
                offline={str(b): sum(row[b] for row in upper) for b in BUDGETS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--verify", type=Path)
    task.add_argument("--emit", choices=POLICIES)
    task.add_argument("--compare", type=Path)
    parser.add_argument("--budget", type=int, default=DEFAULT)
    args = parser.parse_args()
    truths, signature = inputs()
    if args.compare:
        def unique(pairs):
            require(len(dict(pairs)) == len(pairs), "repeated trace field")
            return dict(pairs)
        data = compare(truths, signature, json.loads(args.compare.read_bytes(), object_pairs_hook=unique))
    elif args.emit:
        require(0 <= args.budget <= 2048, "trace budget")
        data = trace(truths, signature, args.emit, args.budget)
    else:
        data = report(truths, signature)
    text = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if args.verify:
        require(text == args.verify.read_text(), "changed comparator output")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
