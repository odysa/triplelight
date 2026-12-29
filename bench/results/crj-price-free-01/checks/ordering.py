"""Independent small checks. No imports from the supplied artifacts."""

from collections import defaultdict
from itertools import combinations, combinations_with_replacement, product
from math import gcd


def rank_one():
    # Enumerate legal original vertex and edge subsets directly, not clique counts.
    edges = tuple(combinations(range(4), 2))
    counts = defaultdict(int)
    for graph in range(1, 1 << len(edges)):
        chosen = [pair for i, pair in enumerate(edges) if graph >> i & 1]
        e = len(chosen)
        b = 1 + max(e, 3)
        w, t = b * 4 + e, b * 3 + 3
        inner_total = 6 * w - 2 * t
        clique = any(set(combinations(triple, 2)) <= set(chosen)
                     for triple in combinations(range(4), 3))
        legal = set()
        for vertex in range(16):
            for edge in range(1 << e):
                if all((vertex >> i) & (vertex >> j) & 1
                       for h, (i, j) in enumerate(chosen) if edge >> h & 1):
                    legal.add(b * vertex.bit_count() + edge.bit_count())
        inner = {u + p for u in legal for p in (0, 3 * w - 2 * t, 5 * w - 2 * t)}
        for d in (1, 2, 4, 6, 8, 9, 12):
            gate = next(g for g in range(inner_total + 1, inner_total + d + 1)
                        if (g + inner_total // 2 - 1) % d == 0)
            m = gate + inner_total // 2
            high = 2 * d * m + 1
            scalar = {x + y for x in {0} | {d * (gate + u) for u in inner}
                      for y in (0, high)}
            assert min(scalar) == 0 and gcd(*scalar) == 1
            # All positive terms cost at least d*gate. Triple sums are too large.
            assert 3 * min(scalar - {0}) > 2 * d * m
            two = {x + y for x in scalar for y in scalar}
            hits = [j for j in range(1, 2 * d + 1)
                    if j * m in (scalar if j == 1 else two)]
            assert hits == ([d, 2 * d] if clique else [2 * d])
            counts[clique] += 1
    return dict(yes=counts[True], no=counts[False])


def frontier(rows):
    # Keep both paid coordinates by retaining each scalar u. E = constant - u.
    best = {}
    keep = set()
    for u, x, y in sorted(rows):
        if u not in best or y < best[u]:
            best[u] = y
            keep.add((u, x, y))
    return keep


def plus(x, y, extra=0):
    return (x[0] + y[0] + 2 * extra,
            x[1] + y[1] - 2 * extra,
            x[2] + y[2] - 2 * extra)


def grouped():
    # A three-member group, one individual, two unselected conflicting indicators.
    # Costs omit intercepts. The OR term uses a reverse cell with one forced owner.
    # Two forward cells with three forced owners each cancel the extra linear cost.
    total = conflicts = 0
    for at, internal, arcs in product(range(4), range(3), range(64)):
        nodes = [(3,), (4,), (5,)]
        nodes.insert(at, (0, 1, 2))
        edges = [[], [(1, 0), (2, 0)], [(2, 1), (1, 0)]][internal].copy()
        for h, (a, b) in enumerate(combinations(nodes, 2)):
            if arcs >> h & 1:
                edges.extend(product(a, b))
        rows, refs = set(), defaultdict(set)
        for z in product((0, 1), repeat=6):
            if any(z[i] > z[j] for i, j in edges):
                continue
            m = sum(z[:3])
            u = 2 * (m - z[3])
            v = 2 * z[4] + 4 * z[5]
            row = (u, -u + v + max(z[4:]), -u - v + sum(z[4:]))
            rows.add(row)
            if m in (0, 3) or z[:3] == (1, 0, 0):
                refs[(min(m, 2), z[3])].add(row)
        refs = {s: frontier(rs) for s, rs in refs.items()}
        compressed = set()
        for i, j in combinations_with_replacement(sorted(refs), 2):
            if i[1] > j[1]:
                continue
            choices = range(1 + int(i[0] == 1) + int(j[0] == 1))
            compressed.update(plus(x, y, r) for x, y, r in product(refs[i], refs[j], choices))
        brute = {plus(x, y) for x, y in combinations_with_replacement(rows, 2)}
        assert compressed <= brute and frontier(compressed) == frontier(brute)
        total += 1
        conflicts += any(len(rs) > 1 for rs in refs.values())
    bad = {x + y + z + 4 * w for x, y, z, w in product((0, 1), repeat=4)
           if max(x, y) <= w}
    assert bad == {0, 1, 4, 5, 6, 7}
    return dict(orders=total, with_conflicts=conflicts, nonuniform=sorted(bad))


def unit_steps():
    total = 0
    for mask in range(1024):
        arcs = [e for i, e in enumerate(combinations(range(5), 2)) if mask >> i & 1]
        states = defaultdict(list)
        for z in product((0, 1), repeat=5):
            if all(z[i] <= z[j] for i, j in arcs):
                states[z[1], z[3]].append((z[0], z[2], z[4]))
        for signs in product((-1, 0, 1), repeat=3):
            for assignments in states.values():
                values = {sum(s * z for s, z in zip(signs, row)) for row in assignments}
                assert max(values) - min(values) + 1 == len(values)
                total += 1
    return total


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions")
    print("rank_one", rank_one())
    print("grouped", grouped())
    print("unit_step_states", unit_steps())
