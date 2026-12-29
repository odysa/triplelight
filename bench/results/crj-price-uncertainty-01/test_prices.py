"""Independent enumeration checks for finite-price inference."""

from fractions import Fraction as Q
from itertools import combinations
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brackets import interval


def brute(points):
    # Normalize both axes. An optimum in two dimensions lies on a vertex
    # or a segment of the convex hull where the two ratios agree.
    u = min(x for x, _ in points)
    e = min(y for _, y in points)
    normalized = [(Q(x, u), Q(y, e)) for x, y in points]
    pure = mix = min(max(a, b) for a, b in normalized)
    for (a, b), (c, d) in combinations(normalized, 2):
        if a < b and c > d:
            p = (c - d) / (c - d + b - a)
            mix = min(mix, p * a + (1 - p) * c)
    return mix, pure


def tests():
    if not __debug__:
        raise RuntimeError("Assertions required")
    count = 0
    for size in range(1, 6):
        for u in combinations(range(1, 10), size):
            for e in combinations(range(1, 10), size):
                if u[-1] > e[0]:
                    continue
                points = list(zip(u, e[::-1]))
                mix, pure = brute(points)
                full = {a: min(y + a * x for x, y in points) for a in (0, 1, 4, 16)}
                for prices in ((0,), (0, 1), (0, 4, 16), (0, 1, 4, 16)):
                    cuts = {a: full[a] for a in prices}
                    lo, upper, single = interval(9, u[0], cuts)
                    assert 1 <= lo <= mix <= upper <= single
                    assert mix <= pure <= single
                    count += 1
    assert count == 2044
    bad = [
        (0, 1, {0: 1}), (2, 0, {0: 1}), (1, 2, {0: 3}),
        (2, 3, {0: 2}), (2, 3, {1: 6}), (2, 3, {0: 3, 1: 7}),
        (2, 3, {0: 3, -1: 0}), (2, 3, {0: 3, 1: 5}),
        (2, 3, {0: 5, 1: 8, 2: 12}), (5, 3, {0: 8, 1: 12.5}),
    ]
    for args in bad:
        try:
            interval(*args)
        except ValueError:
            continue
        raise AssertionError(args)
    print(f"Checked {count} antichain and price-panel combinations. Rejected {len(bad)} invalid inputs.")


if __name__ == "__main__":
    tests()
