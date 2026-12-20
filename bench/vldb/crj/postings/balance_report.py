"""Audit increasing prices against the separate and joint fixed-price optima."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from ..oracle.graph import Graph
from .balanced import lower, predict, verify
from .dispatch import validate
from .exhaustive import DEMANDS, brute
from .frontier import batches
from .mixed import ALPHAS
from .model import Prices
from .report import RESULTS, compare_cases, lines, wd_cases
from .synthetic import verify_occurrences


def fixtures(folder):
    for graph, case, meta in batches(folder):
        demands = list(dict.fromkeys(case.pairs))
        for meeting in (False, True):
            stats, answers = predict(graph, demands, case.plus, case.inverse, meeting)
            verify_occurrences(case, answers, meta)
            yield dict(id=meta["id"], model="meeting" if meeting else "paired",
                       typed=meta["typed"], ordered=meta["ordered"], union=stats)


def audit(stats, roots, posting, delivery, joint, totals):
    constraints = verify(stats, roots, posting, delivery)
    prices = [(1, 0, posting), (0, 1, delivery), *((a, 1, joint[a]) for a in ALPHAS)]
    for alpha, beta, optimum in prices:
        cost = alpha*stats["items"] + beta*stats["events"]
        estimate = lower(constraints, alpha, beta)
        if not estimate <= optimum <= cost:
            raise ValueError("infeasible joint-price envelope")
        key = f"{alpha},{beta}"
        data = totals.setdefault(key, Counter())
        data.update(dict(cases=1, lower=estimate, optimum=optimum, cost=cost))


def wdbench(folder):
    source = folder / "balanced"
    units = lines(folder / "wdbench.jsonl")
    compare_cases(units, list(wd_cases()))
    rows = lines(source / "wdbench.jsonl")
    validate(json.loads((source / "dispatch.json").read_bytes()), rows, balanced=True)
    mixed = lines(folder / "mixed" / "wdbench.jsonl")
    index = {(r["id"], r["model"], r["alpha"]): r["bound"]["lower"] for r in mixed}
    summary = {}
    for base, row in zip(units, rows, strict=True):
        for k in ("id", "model", "rows", "pairs", "positive", "sources", "targets",
                  "prefix_opt", "trace_sha256", "demand_sha256"):
            if row[k] != base[k]:
                raise ValueError("different private input commitment")
        if (row["memo"] != {k: v for k, v in base["memo"].items() if k != "ratio"}
                or row["alpha"] != 0 or row["beta"] != 1):
            raise ValueError("invalid control or pricing sentinel")
        joint = {a: index[row["id"], row["model"], a] for a in ALPHAS}
        audit(row["union"], max(row["sources"], row["targets"]), base["bound"]["lower"],
              base["prefix_opt"], joint, summary.setdefault(row["model"], {}))
    return summary


def report(folder):
    totals = dict(wdbench=wdbench(folder))
    for split in ("tradeoff", "tails"):
        control = lines(folder / "mixed" / f"{split}.jsonl")
        rows = lines(folder / "balanced" / f"{split}.jsonl")
        summary = totals[split] = {}
        for base, row in zip(control, rows, strict=True):
            if any(row[k] != base[k] for k in ("id", "model", "typed", "ordered")):
                raise ValueError("different synthetic case")
            n = int(base["id"].rsplit("-", 1)[1])
            roots = 2*n if base["id"].startswith("shared-hits-") else n
            joint = {a: base["weighted"][str(a)]["opt"] for a in ALPHAS}
            audit(row["union"], roots, base["posting_opt"], base["delivery_opt"],
                  joint, summary.setdefault(row["model"], {}))
    return totals


def exhaustive():
    arcs = list(product(range(3), repeat=2))
    cases = vectors = 0
    for mask in range(1 << len(arcs)):
        graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask >> i & 1])
        for inverse in (False, True):
            posting, n = brute(graph, inverse, Prices())
            delivery, _ = brute(graph, inverse, Prices(alpha=0, beta=1))
            vectors += n
            for key in posting:
                plus, meet = key
                stats, _ = predict(graph, DEMANDS, plus, inverse, meet)
                caps = verify(stats, 2, posting[key], delivery[key])
                if lower(caps, 1, 0) > posting[key] or lower(caps, 0, 1) > delivery[key]:
                    raise ArithmeticError("phase envelope exceeds optimum")
                cases += 1
    return dict(cases=cases, vectors_per_endpoint=vectors, discrepancies=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--predict", type=Path, help="registered tails or tradeoff generator output")
    mode.add_argument("--exhaustive", action="store_true")
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    if args.predict:
        for row in fixtures(args.predict):
            print(json.dumps(row, sort_keys=True), flush=True)
    else:
        print(json.dumps(exhaustive() if args.exhaustive else report(args.results), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
