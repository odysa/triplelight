"""Exploratory bounds under fixed recorded clocks, separate from the registered estimates."""

import argparse
from fractions import Fraction
from itertools import product
from math import prod
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import replay


# These counts coincide for each original order-changing pair. They exclude
# request labels, order keys, crossing flags, branch outcomes and timing.
COUNTS = ("candidates", "matches", "rows", "inner", "weighted", "pushes", "runs")


def compatible(mask, shapes):
    choices = {}
    for i, shape in enumerate(shapes):
        arm = (mask >> i) & 1
        if choices.setdefault(shape, arm) != arm:
            return False
    return True


def arms(mask, keys):
    return ",".join(k for i, k in enumerate(keys) if mask & (1 << i)) or "-"


def rates(costs, packed):
    return [replay.mean(Fraction(n, d) for n, d in zip(costs, packed[arm], strict=True))
            for arm in "FS"]


def minimum(values, masks, omitted=()):
    """Choose only between T and Z. The packed denominators are constant across choices."""
    return min(masks, key=lambda m: (values[m] // prod(totals[m] for totals in omitted), m))


def search(archive):
    policies, folds, summaries = [], [], []
    for cohort, (api, sweep) in product(replay.GROUPS, replay.CELLS):
        group = dict(cohort=cohort, api=api, sweep=sweep)
        keys = replay.GROUPS[cohort]["overall"]
        shapes = [tuple(archive.geometry[k][f] for f in COUNTS) for k in keys]
        packed = {a: [replay.clocks(archive, api, sweep, b, a, keys) for b in replay.BLOCKS]
                  for a in "FS"}
        candidates = range(1 << len(keys))
        costs = []
        # Every choice is constant across all blocks of the cell.
        for b in replay.BLOCKS:
            times = [[int(archive.calls[api, sweep, b, a, k]["ns"]) for a in "TZ"] for k in keys]
            costs.append([sum(t[(m >> i) & 1] for i, t in enumerate(times)) for m in candidates])
        by_choice = list(zip(*costs, strict=True))
        products = [prod(t) for t in by_choice]
        coarse = [m for m in candidates if compatible(m, shapes)]
        replay.check(len(coarse) == (16 if cohort == "primary" else 8), "shape census")
        for m, totals in enumerate(by_choice):
            f, s = rates(totals, packed)
            policies.append(group | dict(mask=m, z_cases=arms(m, keys), compatible=int(m in coarse),
                                         over_f=f, over_s=s))
        for constraint, choices in (("counts", coarse), ("case", candidates)):
            best = minimum(products, choices)
            f, s = rates(by_choice[best], packed)
            withheld = []
            agreement = 0
            for i in range(0, len(costs), 2):
                winner = minimum(products, choices, costs[i:i + 2])
                test = by_choice[winner][i:i + 2]
                withheld.extend(test)
                agreement += winner == best
                folds.append(group | dict(rule=constraint, mirror=i // 2, mask=winner,
                                          z_cases=arms(winner, keys), even_ns=test[0], odd_ns=test[1]))
            omitted_f, omitted_s = rates(withheld, packed)
            summaries.append(group | dict(rule=constraint, choices=len(choices), mask=best,
                                          z_cases=arms(best, keys), over_f=f, over_s=s,
                                          omitted_f=omitted_f, omitted_s=omitted_s, agreement=agreement))
    return dict(policies=policies, folds=folds, summary=summaries)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=ROOT / "source")
    parser.add_argument("--out", type=Path, help="Expand all choices and omissions to a new directory.")
    args = parser.parse_args()
    archive, _ = replay.run(args.source)
    results = search(archive)
    if args.out is not None:
        replay.export(args.out, args.source, results)
    print(replay.serialized(results["summary"]).decode("ascii"), end="")


if __name__ == "__main__":
    main()
