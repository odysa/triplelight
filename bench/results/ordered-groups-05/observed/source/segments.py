"""Check the fixed-width X mask update against strict crossings and a scalar suffix oracle."""

from collections import defaultdict
from itertools import product

import diagnostics
from truth import parse, require

MASK = (1 << 128) - 1


def forbidden(inner, higher):
    """inner is sorted by signed (a,b) rank. higher contains hits from strictly greater h."""
    n = len(inner)
    require(0 < n <= 128 and 0 <= higher < 1 << n, "active bits")
    last = 1 << (n - 1)
    domain = 2 * last - 1
    tier = pair = 1
    for i in range(1, n):
        if inner[i - 1] != inner[i]:
            pair |= 1 << i
            if inner[i - 1][0] != inner[i][0]:
                tier |= 1 << i

    def suffix(hits, starts):
        guarded = hits | last | (starts >> 1)
        return hits | (MASK ^ (guarded ^ (guarded - starts)))

    ends = suffix(higher, pair) & (last | (pair >> 1))
    starts = (ends << 1) & ~tier & domain
    return suffix(starts, tier) & domain


def scalar(inner, higher):
    limits = {}
    for i, (a, b) in enumerate(inner):
        if (higher >> i) & 1:
            limits[a] = min(limits.get(a, b), b)
    return sum(1 << i for i, (a, b) in enumerate(inner) if a in limits and b > limits[a])


def exhaust():
    # Every boundary can denote a tie, a new b, or a new a.
    checked = 0
    for n in range(1, 7):
        for breaks in product((0, 1, 2), repeat=n - 1):
            seq = [(0, 0)]
            for step in breaks:
                a, b = seq[-1]
                seq.append((a + 1, 0) if step == 2 else (a, b + step))
            for hits in range(1 << n):
                require(forbidden(seq, hits) == scalar(seq, hits), "small segmented suffix")
                checked += 1
    for span in (1, 2, 3, 31, 63, 64, 65, 127, 128):
        seq = [(i // span, (i % span) // 2) for i in range(128)]
        for hits in [0, MASK, MASK // 3, *((1 << i) for i in range(128))]:
            require(forbidden(seq, hits) == scalar(seq, hits), "128-bit segmented suffix")
            checked += 1
    return checked


def accepts(graph, q):
    """Equal h entries are pooled at level boundaries. Repeated hits do not affect the test."""
    hidden, lhs, rhs, masks, _ = diagnostics.factors(graph, q)
    require(tuple(k for k, _ in q.keys) == ("?g", "?a", "?" + hidden, "?b"), "alternating keys")
    ranks = {
        term: i
        for i, term in enumerate(
            sorted({v for terms, n in [*lhs.values(), *rhs.values()] for v in terms.values()})
        )
    }
    signs = {k[1:]: -1 if desc else 1 for k, desc in q.keys}

    def rank(terms, key):
        return signs[key] * ranks[terms[key]]

    rows = sorted(((rank(u, "a"), rank(u, "b")), y) for y, (u, n) in rhs.items() for _ in range(n))
    seq = [key for key, _ in rows]
    positions = defaultdict(int)
    for i, (_, y) in enumerate(rows):
        positions[y] |= 1 << i
    groups = defaultdict(lambda: defaultdict(int))
    for x, (u, _) in lhs.items():
        groups[rank(u, "g")][rank(u, hidden)] |= sum(positions[y] for y in masks[x])
    for levels in groups.values():
        higher = 0
        for h, hit in sorted(levels.items(), reverse=True):
            blocked = forbidden(seq, higher)
            require(blocked == scalar(seq, higher), "panel segmented suffix")
            if hit & blocked:
                return False
            higher |= hit
    return True


def verify(graph, requests, expected):
    checked = 0
    for item in expected:
        if item["category"] in ("admit", "cross"):
            got = accepts(graph, parse(requests[item["name"]]))
            require(got == (item["category"] == "admit"), "mask and full order disagree")
            checked += 1
    require(checked == 23, "admission and refusal coverage")
