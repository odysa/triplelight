"""Tiny exact minimax oracle. Input cube size capped at 16 states."""

import json
from collections import defaultdict
from functools import lru_cache
from itertools import product

from family import Domain, Index


def partition(outcomes):
    groups = defaultdict(int)
    for i, v in enumerate(outcomes):
        groups[v] |= 1 << i
    return tuple(sorted(groups.values()))


def dominates(fine, coarse):
    return all(any(not a & ~b for b in coarse) for a in fine)


def queries(n):
    d = Domain(n)
    words = list(product((0, 1), repeat=n))
    joined = [Index(d, x).expand(d.b) for x in words]
    one = [Index(d, x).expand(d.c) for x in words]

    def at(r, width=1, answers=joined):
        return partition(rows[r : r + width] for rows in answers)

    markers = {at(i * d.M + n) for i in range(2 * n)}
    result = {
        "one_sum": {at((n - 1) * d.M + n)},
        "markers": markers,
        "B_one": {at(r) for r in range(d.total)},
        "B_n": {at(r, n) for r in range(d.total - n + 1)},
        "C_half": {at(r, n // 2, one) for r in range(2 * n - n // 2 + 1)},
    }
    # Offset at each nominal beginning and n returned rows reveal both
    # the incoming prefix and the signal. No other n-page is more informative.
    pairs = {
        partition((sum((x + tuple(1 - v for v in x))[:i]), x[i % n]) for x in words)
        for i in range(2 * n)
    }
    assert pairs == {at(i * d.M, n) for i in range(2 * n)}
    assert all(any(dominates(p, q) for p in pairs) for q in result["B_n"])
    return {
        name: sorted(
            q for q in variants if not any(r != q and dominates(r, q) for r in variants)
        )
        for name, variants in result.items()
    }


def query_depth(n, atoms, classes):
    """Min depth of one query over every possible advice preimage."""
    states = 1 << n
    same = [next(mask for mask in classes if mask >> j & 1) for j in range(states)]
    depth = bytearray(1 << states)
    for u in range(1, 1 << states):
        if not u & ~same[(u & -u).bit_length() - 1]:
            continue
        best = n + 1
        for atom in atoms:
            left = u & atom
            if left and left != u:
                h = 1 + max(depth[left], depth[u ^ left])
                if h < best:
                    best = h
                    if best == 1:
                        break
        assert best <= n
        depth[u] = best
    return depth


def minimum_cover(n, depth, t):
    states = 1 << n
    universe = (1 << states) - 1
    table = [[] for _ in range(states)]
    choices = 0
    biggest = 0
    for u in range(universe, 0, -1):
        if depth[u] > t:
            continue
        extra = universe ^ u
        while extra:
            b = extra & -extra
            if depth[u | b] <= t:
                break
            extra ^= b
        else:
            choices += 1
            biggest = max(biggest, u.bit_count())
            for i in range(states):
                if u >> i & 1:
                    table[i].append(u)
    for options in table:
        options.sort(key=int.bit_count, reverse=True)

    @lru_cache(None)
    def solve(u):
        if depth[u] <= t:
            return (u,)
        low = (u.bit_count() + biggest - 1) // biggest
        first = (u & -u).bit_length() - 1
        winner = None
        seen = set()
        for allowed in table[first]:
            rest = u & ~allowed
            if rest in seen:
                continue
            seen.add(rest)
            if winner is not None and 1 + (rest.bit_count() + biggest - 1) // biggest >= len(
                winner
            ):
                continue
            alt = (allowed & u,) + solve(rest)
            if winner is None or len(winner) > len(alt):
                winner = alt
                if len(winner) == low:
                    break
        assert winner is not None
        return winner

    selected = solve(universe)
    used = 0
    for part in selected:
        assert not (part & used) and depth[part] <= t
        used |= part
    assert used == universe
    return dict(
        classes=len(selected),
        bits=(len(selected) - 1).bit_length(),
        maximal=choices,
        max_class=biggest,
        witness=list(map(hex, selected)),
    )


def solve(n):
    assert n in (2, 3, 4)
    words = list(product((0, 1), repeat=n))
    atoms = [sum(1 << k for k, x in enumerate(words) if x[i]) for i in range(n)]
    cache = {}
    results = {}
    for name, patterns in queries(n).items():
        cost = bytearray(1 << (1 << n))
        for p in patterns:
            if p not in cache:
                cache[p] = query_depth(n, atoms, p)
            d = cache[p]
            for u, v in enumerate(d):
                if cost[u] < v:
                    cost[u] = v
        results[name] = dict(
            undominated=len(patterns),
            by_read_cap=[minimum_cover(n, cost, t) for t in range(n + 1)],
        )
    return results


if __name__ == "__main__":
    assert __debug__
    print(json.dumps({str(n): solve(n) for n in range(2, 5)}, indent=2, sort_keys=True))
