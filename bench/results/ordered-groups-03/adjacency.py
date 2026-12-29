"""Bounded model of the list arm, checked against explicit pair expansion."""

from collections import Counter
from itertools import product

from receipts import require


def lists(incident, count, flip, order, limit):
    """The physical relation is indexed by right group, with left groups as bits."""
    if len(order) > 128:
        return None
    selectors = [(1 << i if flip else incident[i]) for i in order]
    offsets, positions = [0], []
    row = bytearray(128)
    for group in range(count):
        probe = incident[group] if flip else (1 << group)
        n = 0
        if probe:
            for j, selector in enumerate(selectors):
                row[n] = j
                n += int(probe & selector != 0)
        if n > min(count * len(order), limit) - len(positions):
            return None
        positions.extend(row[:n])
        offsets.append(len(positions))
    return [tuple(positions[lo:hi]) for lo, hi in zip(offsets[:-1], offsets[1:], strict=True)]


def direct(edges, groups, flip, order):
    # Deliberate expansion with a set of original (left, right) pairs.
    expected = [[] for _ in range(groups)]
    for root, goal in edges:
        outer, inner = (goal, root) if flip else (root, goal)
        for j, occurrence in enumerate(order):
            if occurrence == inner:
                expected[outer].append(j)
    return [tuple(sorted(row)) for row in expected]


def exhaustive():
    seen = Counter()
    seqs = [p for size in (3, 4) for p in product(range(3), repeat=size) if len(set(p)) == 3]
    for words in product(range(1, 8), repeat=3):
        edges = [(i, j) for j, word in enumerate(words) for i in range(3) if word >> i & 1]
        if len({i for i, _ in edges}) != 3:
            continue
        seen["matrices"] += 1
        for flip in (False, True):
            for order in seqs:
                expected = direct(edges, 3, flip, order)
                limit = sum(map(len, expected))
                got = lists(words, 3, flip, order, limit)
                require(got == expected, "positions differ")
                require(lists(words, 3, flip, order, limit - 1) is None, "capacity guard")
                seen["orientations_and_orders"] += 1
                for g, h in ((0, 1), (1, 2), (0, 2)):
                    same = expected[g] == expected[h]
                    require(same == (got[g] == got[h]), "row equality")
                    seen["equal_rows" if same else "different_rows"] += 1
    edges = [(0, 129), (127, 0), (2, 129), (2, 0), (127, 5)]
    words = [0] * 130
    for i, j in edges:
        words[j] |= 1 << i
    for flip in (False, True):
        span = 130 if flip else 128
        inner = (127, 2, 0) if flip else (0, 129, 5)
        for n in (127, 128, 129):
            order = [inner[j % 3] for j in range(n)]
            expected = direct(edges, span, flip, order)
            got = lists(words, span, flip, order, sum(map(len, expected)))
            require(got == (expected if n <= 128 else None), "width boundary")
            seen["sparse_boundaries"] += 1
    return dict(seen)


def verify():
    expected = dict(
        matrices=265,
        orientations_and_orders=22_260,
        equal_rows=6300,
        different_rows=60_480,
        sparse_boundaries=6,
    )
    require(exhaustive() == expected, "finite model coverage")
