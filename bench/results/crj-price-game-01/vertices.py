"""Independent exact LP via all potential bases of small histogram games."""

from collections import Counter
from fractions import Fraction as Q
from itertools import combinations
from pathlib import Path
from random import Random
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from game import robust


def solve(rows):
    for j, row in enumerate(rows):
        pivot = next((i for i in range(j, len(rows)) if rows[i][j]), None)
        if pivot is None:
            return None
        rows[pivot], rows[j] = row, rows[pivot]
        rows[j] = [x / rows[j][j] for x in rows[j]]
        for i, other in enumerate(rows):
            if i != j:
                rows[i] = [x - other[j] * y for x, y in zip(other, rows[j], strict=True)]
    return [row[-1] for row in rows]


def exact(values, keys):
    caps = {i: min(row[i] for row in values) for i in keys}
    highest = Q(0)
    for count in range(1, min(len(keys), len(values)) + 1):
        for plans in combinations(values, count):
            for binds in combinations(keys, count):
                rows = [[Q(row[i]) for row in plans] + [Q(caps[i])] for i in binds]
                x = solve(rows)
                if x is None or min(x) < 0 or sum(x) <= highest:
                    continue
                if all(sum(row[i] * w for row, w in zip(plans, x, strict=True)) <= caps[i] for i in keys):
                    highest = sum(x)
    return 1 / highest


def run():
    rng = Random(317)
    stats = Counter()
    for r in range(3, 7):
        for _ in range(30):
            options = {}
            for _ in range(4):
                mult = [rng.randint(1, r) for _ in range(rng.randint(6, 13))]
                hist = tuple(sorted(Counter(mult).items()))
                options[hist] = tuple(sum(min(k, m) for m in mult) for k in range(1, r + 1))

            def pick(weights):
                return min(
                    options,
                    key=lambda h: sum(options[h][t - 1] * w for t, w in weights),
                )

            ratios = []
            for mode in (False, True):
                keys = range(r) if mode else [0, r - 1]
                ratio = exact(list(options.values()), keys)
                claim = robust(pick, r, all_caps=mode)
                assert Q(claim["value"]) == ratio
                ratios.append(ratio)
                stats["lp_checks"] += 1
                stats["interior_dual"] += int(any(1 < t < r for t, w in claim["dual"]))
                if not mode and r == 3:
                    singles = sum(Q(prob) * dict(h).get(1, 0) for h, prob in claim["support"])
            assert ratios[0] <= ratios[1]
            if r == 3:
                middle = min(row[1] for row in options.values())
                assert 8 * ratios[1] <= 9 * ratios[0] - singles / middle
                stats["width_three_bounds"] += 1
            stats["strict_increases"] += int(ratios[0] < ratios[1])
    return stats


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    print(json.dumps(run(), sort_keys=True))
