"""Exhaust all disjoint tilings and compare row-seam Pareto sets."""

import json
from functools import cache
from itertools import product

from bounds import corners, transpose

from mixed import chords, conflict


def frontier(candidates):
    out = []
    for count, mask in sorted(
        set(candidates), key=lambda v: (v[0], v[1].bit_count(), v[1])
    ):
        if all((prior & mask) != prior for _, prior in out):
            out.append((count, mask))
    return tuple(out)


def exact(n):
    rectangles = [[] for _ in range(n * n)]
    for x, y in product(range(n), repeat=2):
        for end in range(x + 1, n + 1):
            for stop in range(y + 1, n + 1):
                bits = sum(
                    1 << (i * n + j) for i in range(x, end) for j in range(y, stop)
                )
                rectangles[x * n + y].append(bits)

    @cache
    def solve(mask):
        if not mask:
            return ((0, 0),)
        first = (mask & -mask).bit_length() - 1
        candidates = []
        for rect in rectangles[first]:
            if rect & mask != rect:
                continue
            # A new internal seam joins edge-adjacent occupied cells
            # with exactly one cell in the chosen rectangle.
            cuts = mask & (mask >> n) & (rect ^ (rect >> n))
            for count, rest in solve(mask ^ rect):
                candidates.append((count + 1, rest | cuts))
        return frontier(candidates)

    return solve


def mixed_frontier(mask, n):
    columns = [(mask >> (i * n)) & ((1 << n) - 1) for i in range(n)]
    rows = transpose(columns, n)
    vertical, horizontal = chords(columns, n), chords(rows, n)
    chi, _, reflex = corners(columns, n)
    plans = []
    for choices in range(1 << len(vertical)):
        selected = [v for i, v in enumerate(vertical) if choices >> i & 1]
        kept = sum(all(not conflict(v, h) for v in selected) for h in horizontal)
        cut = sum(1 << ((x - 1) * n + y) for x, a, b in selected for y in range(a, b))
        plans.append((chi + reflex - len(selected) - kept, cut))
    return frontier(plans)


def report(n=4):
    dp = exact(n)
    histogram = {}
    largest = []
    witness = None
    for mask in range(1 << (n * n)):
        expected = dp(mask)
        plans = mixed_frontier(mask, n)
        assert plans == expected, (mask, plans, expected)
        histogram[len(plans)] = histogram.get(len(plans), 0) + 1
        if len(plans) > len(largest):
            witness, largest = mask, plans
    return dict(
        size=n,
        checked=sum(histogram.values()),
        histogram=histogram,
        first_largest=dict(mask=witness, plans=largest),
    )


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
