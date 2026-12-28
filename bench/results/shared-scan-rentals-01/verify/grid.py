"""Reconstruct the price grid counts using the primitive-action oracle."""

from collections import Counter
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import bits, covers, mask, offers, online, parts, rental_cost, shortest
from prices import exercise

ZERO = (0, 0, 0)


def check_grid(scale):
    builds = (2, 2, 1)
    edges = [(0, 0), (0, 1), (1, 0)]
    valid = (0, 1, 2, 4)
    p = online.Policy(edges, builds, lambda s: len(s) <= 1, scale)
    offers_grid = [
        ({0: a, 1: b}, {0: c, 1: d}, e)
        for a, b, c, d, e in [
            (4, 4, 4, 4, builds),
            (1, 2, 4, 3, builds),
            (5, 3, 0, 3, (1, 2, 1)),
            (0, 0, 0, 0, ZERO),
            (2, 1, 2, 3, (0, 1, 1)),
        ]
    ]
    rho = 2 * scale + 1
    stats = Counter()
    states = [ZERO]
    for i, b in enumerate(builds):
        for v in range(1, 1 + scale * b):
            state = [0, 0, 0]
            state[i] = v
            states.append(tuple(state))
            if v != scale * b:
                state[i] = -v
                states.append(tuple(state))
    assert len(states) == 10 * scale - 2

    def phi(t, resident):
        # Add one contribution per key according to the four paid/trial states.
        total = 0
        for i, v in enumerate(t):
            if resident & (1 << i):
                total += rho * scale * builds[i] - (scale if v < 0 else scale + 1) * abs(v)
            else:
                total += (scale + (v < 0)) * abs(v)
        return total

    for wanted, actual in product(range(8), offers_grid):
        ids = frozenset(bits(wanted))
        operations = offers(edges, actual)
        subset_costs = covers(3, operations)
        offline = {
            src: shortest({src: 0}, valid, builds, ZERO, 0, wanted, operations) for src in valid
        }
        for predicted, start in product(offers_grid, states):
            v = p.serve(start, ids, *predicted)
            missing = wanted & ~mask(v.hits)
            x = v.funding.credit
            total = sum(x[i] for i in bits(missing))
            rent = rental_cost(actual, v)
            spent = rent + sum(builds[i] for i in v.built)
            defect = max(
                sum(x[i] for i in bits(s)) - scale * subset_costs[s] for s in parts(missing)
            )
            adjustment = rho * defect + scale * (rent - total)
            stats["batches"] += 1
            stats["dual_overflow"] += defect > 0
            stats["negative_adjustment"] += adjustment < 0
            stats["underfunded"] += rent > total
            for old, new in product(valid, repeat=2):
                loss = (
                    scale * (spent - rho * offline[old][new]) + phi(v.state, new) - phi(start, old)
                )
                assert loss <= adjustment
                stats["comparisons"] += 1
                stats["uncorrected_violations"] += loss > 0
                stats["positive_tight"] += 0 < adjustment == loss
    assert dict(stats) == exercise(scale)
    return stats


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = Counter()
    for scale in (1, 2, 4):
        result = check_grid(scale)
        total.update(result)
        print(scale, dict(sorted(result.items())))
    print("Total", dict(sorted(total.items())))
