"""Verify the explicit graphs and the exact price and small-support formulas."""

from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from example import certificate, graph, role_counts, split_rows


def adjacency(instance):
    n = instance["vertices"]
    forward, reverse = ([[] for _ in range(n + 1)] for _ in range(2))
    for u, v in instance["arcs"]:
        assert 1 <= u <= n and 1 <= v <= n and v not in forward[u]
        forward[u].append(v)
        reverse[v].append(u)
    seen = {1}
    pending = [1]
    for v in pending:
        adjacent = forward[v] + reverse[v]
        assert len(adjacent) <= 3
        for u in adjacent:
            if u not in seen:
                seen.add(u)
                pending.append(u)
    assert len(seen) == n
    remaining = list(map(len, reverse))
    order = [u for u in seen if remaining[u] == 0]
    for u in order:
        for v in forward[u]:
            remaining[v] -= 1
            if remaining[v] == 0:
                order.append(v)
    assert len(order) == n
    for start, target in instance["demands"]:
        paths = Counter({start: 1})
        for u in order:
            for v in forward[u]:
                paths[v] += paths[u]
        assert all(paths[t] == int(t == target) for _, t in instance["demands"])
    return forward, reverse


def search(adj, path, reversed_order):
    """Recover the real list addresses and first arrivals, including empty ends."""
    line = set(path)
    start = path[0]
    arrival = {start: (0, 0)}
    queue = [start]
    payload = set()
    private = 0
    for u in queue:
        previous = 0
        for v in sorted(adj[u], reverse=reversed_order) + [0]:
            if u in line and (not v or v in line):
                private += 1
            else:
                assert (u, previous) not in payload
                payload.add((u, previous))
            previous = v
            if v and v not in arrival:
                queue.append(v)
                arrival[v] = private, len(payload)
    assert arrival[path[-1]] == (2 * len(path) - 3, len(payload))
    return arrival, payload


def profiles(instance, adjacency_lists, order):
    paths = instance["paths"]
    m = len(paths)
    owners = {}
    corners = 0
    for j, path in enumerate(paths):
        forward, reverse = adjacency_lists
        f, left = search(forward, path, order)
        b, right = search(reverse, path[::-1], order)
        assert f.keys() & b.keys() == set(path)
        for role, cells in enumerate((left, right)):
            for cell in cells:
                key = role, cell
                owners[key] = owners.get(key, 0) | (1 << j)
        # All minimal arrival/meeting witnesses for this private path.
        length = len(path) - 1
        for i, u in enumerate(path):
            (fp, fa), (bp, ba) = f[u], b[u]
            assert fp + bp == 2 * length - 2 + int(i in (0, length))
            if 2 * i > length:
                assert fa == len(left)
            else:
                assert ba == len(right)
            if i in (1, length - 1):
                assert fa == 0 or ba == 0
            corners += 1
    grouped = Counter((role, mask) for (role, _), mask in owners.items())
    # In the reverse role the last target owns only the last marker suffix.
    expected = Counter()
    for role, (private, shared) in enumerate(role_counts(m)):
        mask = 0
        for i in range(1, m + 1):
            bit = 1 << (m - i if role else i - 1)
            expected[role, bit] += private[i] + 1 - (shared[2] if i == 1 else 0)
            mask |= bit
            if i > 1:
                expected[role, mask] += 2 if i < m else shared[i]
    assert grouped == expected
    return grouped, corners


def check_graph(m):
    instance = graph(m)
    adj = adjacency(instance)
    first, n = profiles(instance, adj, False)
    second, n2 = profiles(instance, adj, True)
    assert first == second and n == n2
    for meet in (False, True):
        rows = split_rows(m, meet)
        path_charge = sum(2 * len(p) - 3 - meet for p in instance["paths"])
        for mask in range(1 << m):
            counts = Counter()
            for (role, bits), amount in first.items():
                counts[(bits & (~mask if role else mask)).bit_count()] += amount
            real = [path_charge + sum(n * min(k, j) for j, n in counts.items())
                    for k in range(1, m + 1)]
            split = mask.bit_count() if mask & 1 else m
            best = rows[split - 1]
            assert all(x >= y for x, y in zip(real, best))
            assert (real == best) == (mask == (1 << split) - 1)
    raw = json.dumps(instance, separators=(",", ":")).encode()
    return dict(width=m, vertices=instance["vertices"], edges=len(instance["arcs"]),
                witnesses_both_orders=n + n2, directions_per_model=1 << m,
                graph_sha256=sha256(raw).hexdigest())


def solve(matrix):
    """Rational Gauss-Jordan elimination for small packing bases."""
    n = len(matrix)
    for j in range(n):
        pivot = next((i for i in range(j, n) if matrix[i][j]), None)
        if pivot is None:
            return None
        matrix[j], matrix[pivot] = matrix[pivot], matrix[j]
        matrix[j] = [Q(z, matrix[j][j]) for z in matrix[j]]
        for i in range(n):
            if i != j and matrix[i][j]:
                matrix[i] = [x - matrix[i][j] * y for x, y in zip(matrix[i], matrix[j])]
    return [row[-1] for row in matrix]


def basis_optima(rows, floors):
    # Any positive packing vertex of support s has s independent tight caps.
    m = len(rows)
    best = None
    by_size, omitted = [], [None] * m
    for s in range(1, m + 1):
        for ids in combinations(range(m), s):
            cols = list(zip(*(rows[i] for i in ids)))
            for tight in combinations(range(m), s):
                mass = solve([list(cols[k]) + [floors[k]] for k in tight])
                if not mass or min(mass) <= 0:
                    continue
                failures = [k for k, col in enumerate(cols) if dot(mass, col) > floors[k]]
                if not failures:
                    best = min(best, 1 / sum(mass)) if best else 1 / sum(mass)
                if len(failures) <= 1:
                    for k in failures or range(m):
                        if omitted[k] is None or omitted[k] > 1 / sum(mass):
                            omitted[k] = 1 / sum(mass)
        by_size.append(best)
    return by_size, omitted


def dot(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True))


def small_lotteries(rows, b):
    """Closed-form optima with at most two and three splits."""
    m = len(rows)
    u, t = 4 * m**2, 4 * m**2 + 1
    if m == 2:
        v, _, p = certificate(m, rows)
        return (v, p), (v, p)
    offers = []
    for j, a in ((1, Q(t + 2 * (m - 2), b[-2])), (m - 1, Q(t, b[0]))):
        chance = Q(u, b[-1]) / (a + Q(u - 2 * (m - j - 1), b[-1]))
        law = [Q(0)] * m
        law[j - 1], law[-1] = chance, 1 - chance
        offers.append((1 + chance * a, law))
    x = Q(8 * m + 1, 4)
    y = (b[0] - (10 * m - 3) * x) / t
    delta = u / (b[-1] + (u - 2 * (m - 2)) * x + u * y)
    law = [Q(0)] * m
    law[0], law[-2], law[-1] = delta * x, delta * y, 1 - delta * (x + y)
    return min(offers), (1 + delta, law)


def one_fewer(rows, b, v, w, p):
    """Reach the first zero of a probability by allowing slack at one cap."""
    m = len(rows)
    (_, f), (_, g) = role_counts(m)
    d = 2 * m * (8 * m**2 + 3 * m)
    best = None
    for k in range(m):
        residual = b.copy()
        residual[k] -= dot(w, b) / w[k]
        rhs = [Q(0), Q(0)] + [y - x for x, y in zip(residual, residual[1:])]
        cdf = [Q(0)] * (m + 2)
        cdf[m] = -Q(rhs[m], f[m])
        for i in range(2, m):
            other = m + 1 - i
            cdf[i] = Q(g[i] * rhs[other] + f[other] * rhs[i], 4 * d)
        change = [cdf[i + 1] - cdf[i] for i in range(1, m + 1)]
        if m <= 8:
            assert [dot(change, col) for col in zip(*rows)] == residual
        for j, slope in enumerate(change):
            if slope < 0:
                step = -p[j] / slope
                if best is None or step < best[0]:
                    best = step, j, k, change
    gap, removed, relaxed, change = best
    law = [a + gap * c for a, c in zip(p, change)]
    assert min(law) == law[removed] == 0 and sum(law) == 1
    assert max(dot(law, col) / floor for col, floor in zip(zip(*rows), b)) == v + gap
    return dict(gap=str(gap), missing_split=removed + 1, relaxed_cap=relaxed + 1)


def check_game(m, meeting):
    rows = split_rows(m, meeting)
    b = list(map(min, zip(*rows)))
    v, w, p = certificate(m, rows)
    assert min(w + p) > 0 and sum(p) == sum(w) == 1
    assert b[:-1] == rows[-1][:-1] and rows[-1][-1] - b[-1] == 4 * m**2
    assert all(dot(w, row) == v * dot(w, b) for row in rows)
    assert all(dot(p, col) == v * floor for col, floor in zip(zip(*rows), b))
    pair, triple = small_lotteries(rows, b)
    for value, prob in (pair, triple):
        assert min(prob) >= 0 and sum(prob) == 1
        assert value == max(dot(prob, col) / floor for col, floor in zip(zip(*rows), b))
    if m >= 3:
        E = sum(w[i - 1] * (i - 1) * (m - 1 - i) for i in range(1, m))
        d = 2 * m * (8 * m**2 + 3 * m)
        assert E == Q((m - 2) * ((m - 2)**2 - 1), 3 * d)
        assert (triple[0] - v) * dot(w, b) == (triple[0] - 1) * E
    result = dict(width=m, meeting=meeting, optimum=str(v), minimum_mass=str(min(p)),
                  two=str(pair[0]), three=str(triple[0]),
                  one_fewer=one_fewer(rows, b, v, w, p))
    if m <= 6:
        brute, omitted = basis_optima(rows, b)
        assert max(omitted) < v
        result["omit_cap"] = list(map(str, omitted))
        assert brute[-1] == v < brute[-2]
        assert brute[-2] - v == Q(result["one_fewer"]["gap"])
        assert brute[1] == pair[0] and brute[min(m, 3) - 1] == triple[0]
        result["all_support_limits"] = list(map(str, brute))
    if m == 3:
        result.update(rows=rows, floors=b, law=list(map(str, p)), prices=list(map(str, w)),
                      two_plan_law=list(map(str, pair[1])))
    return result


def legacy_index_test():
    """Old fan convention. Root r joins center r-1 and cannot see lower indices."""
    for r in range(3, 11):
        for j in range(1, r + 1):
            reachable = {min(j, r - 1)}
            for i in range(1, r - 1):
                if i in reachable:
                    reachable.add(i + 1)
            correct = {i for i in range(1, r) if min(j, r - 1) <= i}
            legacy = {i for i in range(1, r) if j <= i or j == r}
            assert reachable == correct and (reachable != legacy) == (j == r)
        assert reachable == {r - 1}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    legacy_index_test()
    edge = graph(1)
    fwd, rev = adjacency(edge)
    assert search(fwd, [1, 2], False)[0][2] == (1, 0)
    assert search(rev, [2, 1], False)[0][1] == (1, 0)
    result = {
        "legacy_index_widths": list(range(3, 11)),
        "graphs": [check_graph(m) for m in range(2, 8)],
        "games": [check_game(m, meet) for m in [2, 3, 4, 5, 6, 7, 8, 12, 32, 64]
                  for meet in (False, True)],
    }
    print(json.dumps(result, sort_keys=True, indent=2))
