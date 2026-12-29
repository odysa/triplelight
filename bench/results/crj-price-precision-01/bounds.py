"""Independent exact checks of the selected-row bound and the projected minors."""

import json
from fractions import Fraction as Q
from itertools import combinations
from math import factorial, lcm, prod


def check(ok, label):
    if not ok:
        raise ArithmeticError(label)


def insertion():
    trials = 0
    for d in range(2, 10):
        indices = set(range(1, d + 1))
        jac = {}
        for s in range(d + 1):
            for ks in combinations(sorted(indices), s):
                val = prod((Q(k - a, k) for a, k in zip((0,) + ks, ks)), start=Q(1))
                check(val * factorial(d) <= (2 * (d - 1)) ** (d - s), "selected determinant")
                jac[ks] = val
                for i, k in enumerate(ks):
                    before = jac[ks[:i] + ks[i + 1:]]
                    check(1 <= before / val <= (2 * (d - 1) if i + 1 < s else d), "insertion")
                    trials += 1
    return trials


def caps(hist):
    return tuple(sum(h * min(i, j) for j, h in enumerate(hist, 1))
                 for i in range(1, len(hist) + 1))


def inverse(c):
    slopes = [j - i for i, j in zip((0,) + c, c)]
    return tuple(i - j for i, j in zip(slopes, slopes[1:] + [0]))


def det(cols):
    if not cols:
        return 1
    return sum((-1) ** i * x * det([a[:i] + a[i + 1:] for a in cols[1:]])
               for i, x in enumerate(cols[0]) if x)


def minus(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def minor(cols, ks):
    return det([tuple(c[k - 1] for k in ks) for c in cols])


def projected():
    # All bases of distinct simplex vertices. Noncentral basepoints also tested.
    trials = 0
    for d in range(2, 7):
        B = 2 * lcm(*range(1, d + 1))
        vertices = [caps(tuple(B // j if j == i else 0 for j in range(1, d + 1)))
                    for i in range(d + 1)]
        check(all(caps(inverse(c)) == c for c in vertices), "inverse")
        for p in range(d):
            for origin in vertices:
                others = [c for c in vertices if c != origin]
                for subset in combinations(others, p):
                    delta = [minus(c, origin) for c in subset]
                    hist = [inverse(x) for x in delta]
                    completion = abs(det(delta + [(1,) * d])) if p == d - 1 else None
                    for ks in combinations(range(2, d + 1), p):
                        v = abs(minor(hist, ks))
                        check(v * prod(ks) <= B ** p, "projected minor")
                        if completion is not None:
                            check(completion == v, "cofactor sum")
                        trials += 1
    return trials


if __name__ == "__main__":
    print(json.dumps(dict(insertion_through_9=insertion(), minors_through_6=projected()),
                     indent=2, sort_keys=True))
