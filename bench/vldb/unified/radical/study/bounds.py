#!/usr/bin/env python3
"""Exact disjoint partitions and separator counts on fixed binary grids."""

from functools import cache
from fractions import Fraction
from itertools import product
import json


def segments(bits, size):
    spans = set()
    at = 0
    while at < size:
        if not bits >> at & 1:
            at += 1
            continue
        start = at
        while at < size and bits >> at & 1:
            at += 1
        spans.add((start, at))
    return spans


def directional(columns, height):
    total = chord = 0
    prior = 0
    runs = set()
    for now in columns:
        active = segments(now, height)
        total += len(active - runs)
        changed = prior ^ now
        for start, stop in segments(prior & now, height):
            if start > 0 and changed >> (start - 1) & 1 and changed >> stop & 1:
                chord += 1
        prior, runs = now, active
    return total, chord


def corners(columns, height):
    chi = convex = reflex = 0
    prior = 0
    for now in [*columns, 0]:
        both = prior & now
        chi += now.bit_count() - (now & (now >> 1)).bit_count()
        chi += (both & (both >> 1)).bit_count() - both.bit_count()
        for k in range(height + 1):
            left = ((prior << 1) >> k) & 3
            right = ((now << 1) >> k) & 3
            occupied = left.bit_count() + right.bit_count()
            if occupied == 1:
                convex += 1
            elif occupied == 2 and left and right and left != right:
                convex += 2
            elif occupied == 3:
                reflex += 1
        prior = now
    return chi, convex, reflex


def transpose(columns, height):
    return [sum((x >> j & 1) << i for i, x in enumerate(columns)) for j in range(height)]


def exact_solver(width, height):
    # Every nonempty remainder has a first 1. Any covering rectangle
    # must start at that cell, as every earlier cell is absent.
    masks = [[] for _ in range(width * height)]
    for i, j in product(range(width), range(height)):
        for end in range(i + 1, width + 1):
            for stop in range(j + 1, height + 1):
                cells = sum(1 << (x * height + y)
                            for x in range(i, end) for y in range(j, stop))
                masks[i * height + j].append(cells)

    @cache
    def solve(mask):
        if not mask:
            return 0
        first = (mask & -mask).bit_length() - 1
        return 1 + min(solve(mask ^ chosen) for chosen in masks[first]
                       if mask & chosen == chosen)
    return solve


def exhaustive(size=4):
    solve = exact_solver(size, size)
    worst = [(Fraction(0), 0)] * 2
    best_equal = first_equal = 0
    for mask in range(1 << (size * size)):
        columns = [(mask >> (x * size)) & ((1 << size) - 1) for x in range(size)]
        optimal = solve(mask)
        a, u = directional(columns, size)
        b, v = directional(transpose(columns, size), size)
        chi, convex, reflex = corners(columns, size)
        assert convex - reflex == 4 * chi
        assert (a, b) == (chi + reflex - u, chi + reflex - v)
        assert 4 * optimal >= convex + reflex
        assert optimal >= chi + reflex - u - v
        assert max(a, b) <= 3 * optimal and a + b <= 4 * optimal
        assert optimal <= min(a, b)
        best_equal += int(optimal == min(a, b))
        first_equal += int(optimal == a)
        if optimal:
            for index, value in enumerate([a, min(a, b)]):
                ratio = Fraction(value, optimal)
                if ratio > worst[index][0]:
                    worst[index] = ratio, mask
    return dict(size=size, tested=1 << (size * size),
                first_exact=first_equal, best_exact=best_equal,
                maximum=[dict(ratio=str(r), witness_mask=m) for r, m in worst])


def family(m):
    # Top and bottom bars plus m separated bridges. The other block
    # is its transpose, placed on the diagonal with no shared row or column.
    cols = [5, 7] * m + [5]
    dual = transpose(cols, 3)
    diagonal = cols + [value << 3 for value in dual]
    a, _ = directional(cols, 3)
    b, _ = directional(dual, len(cols))
    c, _ = directional(diagonal, len(diagonal))
    d, _ = directional(transpose(diagonal, len(diagonal)), len(diagonal))
    assert (a, b) == (3 * m + 2, m + 2)
    assert c == d == a + b
    return dict(bridges=m, fixed=a, fixed_feasible=b,
                dual=c, dual_feasible=2 * b)


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=exhaustive(),
                          combs=[family(m) for m in [1, 2, 5, 17, 64, 256]]), indent=2))
