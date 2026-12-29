"""Reproduce the finite checks in the fair-bit note with no project dependencies."""

import json
from collections import Counter
from fractions import Fraction as F
from itertools import combinations_with_replacement, product
from math import gcd, lcm, prod


def mean_bits(law):
    """Sum unresolved prefix counts over a preperiod and one repeating cycle."""
    assert sum(law) == 1 and min(law) >= 0
    state = tuple(p % 1 for p in law)
    partial, scale = F(0), F(1)
    history = {}
    while state not in history:
        history[state] = partial, scale
        partial += scale * sum(state)
        scale /= 2
        state = tuple(2 * p % 1 for p in state)
    prefix, initial_scale = history[state]
    return prefix + (partial - prefix) / (1 - scale / initial_scale)


def digit_law(marginals, ones_tail=()):
    """Aggregate the signature columns. Bit j of each mask is coordinate j."""
    state = tuple(marginals)
    assert min(state) >= 0 and max(state) <= 1
    seen, masks = {}, []
    while state not in seen:
        seen[state] = len(masks)
        doubled = [2 * p for p in state]
        digits = [int(x > 1 or (x == 1 and j not in ones_tail))
                  for j, x in enumerate(doubled)]
        masks.append(sum(digit << j for j, digit in enumerate(digits)))
        state = tuple(x - digit for x, digit in zip(doubled, digits))
    start = seen[state]
    period = len(masks) - start
    law = Counter()
    for i, mask in enumerate(masks):
        mass = F(1, 2 ** (i + 1))
        if i >= start:
            mass *= F(2 ** period, 2 ** period - 1)
        law[mask] += mass
    assert sum(law.values()) == 1
    for j, p in enumerate(marginals):
        assert sum(mass for z, mass in law.items() if z & (1 << j)) == p
    return law, period


def check_dyadics():
    # Implication z_0 <= z_1 forbids mask 1. Only the alternative 1/2 works.
    means = (F(1, 3), F(1, 2))
    canonical, _ = digit_law(means)
    alternate, _ = digit_law(means, ones_tail=(1,))
    assert canonical[1] > 0 and alternate[1] == 0
    assert mean_bits(alternate.values()) == 2
    fixed, _ = digit_law((F(0), F(1)))
    assert fixed == {2: 1} and mean_bits(fixed.values()) == 0


def check_rounding():
    """Exercise retention plus residual thresholding on one three-component order."""
    q = 12
    legal = tuple(z for z in range(8) if (z & 3) != 1)
    checked = reduced = strict = 0
    for draw in combinations_with_replacement(legal, q):
        original = Counter(draw)
        heights = [sum((z >> j) & 1 for z in draw) for j in range(3)]
        stride = gcd(q, *heights)
        if all(c % stride == 0 for c in original.values()):
            continue
        checked += 1
        slots = q // stride
        keep = Counter({z: c // stride for z, c in original.items()})
        remainder = [h // stride - sum(c for z, c in keep.items() if z & (1 << j))
                     for j, h in enumerate(heights)]
        residual = slots - sum(keep.values())
        assert 0 <= min(remainder) <= max(remainder) <= residual
        for t in range(1, residual + 1):
            keep[sum(1 << j for j, h in enumerate(remainder) if h >= t)] += 1
        completed = {z: c * stride for z, c in keep.items() if c}
        assert sum(completed.values()) == q and set(completed) <= set(legal)
        for j, h in enumerate(heights):
            assert sum(c for z, c in completed.items() if z & (1 << j)) == h
        # Two cell types, one per orientation, each with all three owners.
        improvement = False
        for flip, k in product((0, 7), (1, 2, 3)):
            costs = {z: min(k, (z ^ flip).bit_count()) for z in legal}
            before, after = (sum(c * costs[z] for z, c in law.items())
                             for law in (original, completed))
            assert after <= before
            improvement |= after < before
        strict += improvement
        # Common denominator q gives an integer test for H(after) <= H(before)+1.
        before, after = (prod(c ** c for c in law.values()) for law in (original, completed))
        assert before <= (2 ** q) * after
        reduced += len(completed) < len(original)
    assert checked and strict and reduced
    return dict(nontrivial_laws=checked, lower_cap_cost=strict, lower_support=reduced)


def example():
    d, u, v = 399, 244, 307
    options = []
    for z in range(u + v - d, min(u, v) + 1):
        counts = [d - u - v + z, u - z, v - z, z]
        options.append((mean_bits([F(w, d) for w in counts]), counts))
    assert len(options) == 93
    cost3, counts3 = min((cost, c) for cost, c in options if 0 in c)
    cost4, counts4 = min(options)
    assert (cost3, counts3) == (F(639094, 262143), [92, 0, 63, 244])
    assert (cost4, counts4) == (F(526210, 262143), [54, 38, 101, 206])
    law, period = digit_law((F(u, d), F(v, d)))
    slots = lcm(*(p.denominator for p in law.values()))
    assert period == 18 and slots == 262143 and mean_bits(law.values()) == 2
    counts = [int(slots * law[z]) for z in range(4)]
    assert counts == [35848, 24596, 65987, 135712]
    return dict(order="00,10,01,11", laws_checked=len(options),
                best_three=counts3, mean_three=str(cost3),
                best_399=counts4, mean_399=str(cost4),
                best_unrestricted=counts, mean_unrestricted=2, slots=slots)


def workloads(origin, left, right, means, mu, price):
    """Verify the supporting price, rank and exact target on the four corners."""
    assert left[0] * right[1] != left[1] * right[0]
    assert all(a > 0 > b and c < 0 for a, b, c in (left, right))
    rows = [tuple(o + (z & 1) * x + (z >> 1) * y
                  for o, x, y in zip(origin, left, right)) for z in range(4)]
    floors = tuple(map(min, zip(*rows)))
    assert len({sum(w * c for w, c in zip(price, row)) for row in rows}) == 1
    p, q = means
    assert 0 < p < 1 and 0 < q < 1 and p != q and p + q != 1
    for b, o, x, y in zip(floors, origin, left, right):
        assert o + p * x + q * y == mu * b
    return rows, floors


def quadratic(j):
    assert j >= 4 and j % 2 == 0 and j % 3 != 2
    d, u, v = 25 * j * j - 1, j * (15 * j + 1), 20 * j * j - 3 * j - 1
    assert gcd(d, u) == 1 and d % 2 == 1
    assert 9 * d < 16 * u < 10 * d and 12 * d < 16 * v < 13 * d
    t = 5 * j
    a, b, c = 3 * j + 3, 21 * j - 39, 36 * j + 36
    origin = (12 * t + 24 + a + b + c, 24 * t + 36 + a + 2 * b + 2 * c,
              27 * t + 39 + a + 2 * b + 3 * c)
    left = (2 * t + 1, -7 * t - 2, -7 * t - 5)
    right = (t + 2, -2 * t - 7, -5 * t - 7)
    assert left[0] * right[1] - left[1] * right[0] == 3 * d
    rows, floors = workloads(origin, left, right, (F(u, d), F(v, d)),
                              F(13, 12), (7, 1, 1))
    assert floors == (12 * (10 * j + 2), 12 * (16 * j + 2), 12 * (19 * j + 5))
    return rows, floors, (a, b, c)


def tree_parameters(m):
    n = m + 1
    p, q = (F(2 ** (k - 1), 2 ** k - 1) for k in (m, n))
    d = (2 ** m - 1) * (2 ** n - 1)
    assert d == lcm(p.denominator, q.denominator)
    u, v = int(d * p), int(d * q)
    b = (2 * u + 3 * v, 3 * (d - u) + 4 * (d - v), 3 * (d - u) + 5 * (d - v))
    h = tuple(x - y for x, y in zip(b, (22, 27, 27)))
    a, pair, triple = 2 * h[0] - h[1], 2 * h[1] - h[0] - h[2], h[2] - h[1]
    assert a >= 10 and pair >= 3 and triple >= 1
    assert (a % 2, pair % 2, triple % 2, h[2] % 2) == (0, 1, 1, 1)
    origin = tuple(x + y for x, y in zip(h, (22, 34, 35)))
    rows, floors = workloads(origin, (2, -3, -3), (3, -4, -5), (p, q),
                              1 + F(1, d), (3, 1, 1))
    assert floors == b
    law, period = digit_law((p, q))
    assert period == m * n and len(law) == 4 and mean_bits(law.values()) == 2
    slots = lcm(*(x.denominator for x in law.values()))
    assert slots == 2 ** (m * n) - 1 and law[3] == F(2 ** (m * n - 1), slots)
    return rows, b, (a, pair, triple), h, d, slots


class Graph:
    """Construct directed paths and replay full, oriented posting streams."""

    def __init__(self):
        self.forward = []
        self.reverse = []

    def arc(self, u, v):
        self.forward[u].append(v)
        self.reverse[v].append(u)

    def path(self, events, dest=None):
        # A parity mismatch requires a single chord in the quadratic family.
        size = (events + int(dest is None)) // 2
        first = len(self.forward)
        for adj in (self.forward, self.reverse):
            adj.extend([] for _ in range(size))
        path = list(range(first, first + size))
        if dest is not None:
            path.append(dest)
        for u, v in zip(path, path[1:]):
            self.arc(u, v)
        if size + len(path) - 1 < events:
            self.arc(first, path[2])
        return first, first + size - 1

    def check_tree(self):
        assert sum(map(len, self.forward)) == len(self.forward) - 1
        queue, visited = [0], {0}
        for u in queue:
            neighbors = self.forward[u] + self.reverse[u]
            assert len(neighbors) <= 3
            for v in neighbors:
                if v not in visited:
                    queue.append(v)
                    visited.add(v)
        assert len(visited) == len(self.forward)

    def owners(self, src, dst, descending):
        cells = {}
        visited = []
        for i, root in enumerate(src + dst):
            rev = i >= len(src)
            adj = self.reverse if rev else self.forward
            queue, seen = [root], {root}
            for u in queue:
                prev = None
                for v in [*sorted(adj[u], reverse=descending), None]:
                    address = (rev, u, prev)
                    assert cells.get(address, 0) & (1 << i) == 0
                    cells[address] = cells.get(address, 0) | (1 << i)
                    if v is not None and v not in seen:
                        seen.add(v)
                        queue.append(v)
                    prev = v
            visited.append(seen)
        assert all(x.isdisjoint(y) for x in visited[:len(src)] for y in visited[len(src):])
        assert max(mask.bit_count() for mask in cells.values()) == 3
        return Counter(cells.values())


def covers(graph, src, dst, blocks, rows, floors, price, extra=False):
    """Enumerate whole-root covers. The price includes the linear cap."""
    pairs = [pair for left, right in blocks for pair in product(left, right)]
    if extra:
        pairs.append((0, 2))
    demands = [(1 << i) | (1 << (len(src) + j)) for i, j in pairs]
    assert len(set(demands)) == len(demands)
    target = sum(x * w for x, w in zip(rows[0], price))
    for descending in (False, True):
        owners = graph.owners(src, dst, descending)
        low = [sum(rows[0])] * 3
        tight, count = [], 0
        for mask in range(1 << (len(src) + len(dst))):
            if not all(mask & pair for pair in demands):
                continue
            count += 1
            amounts = [0] * 4
            for group, freq in owners.items():
                amounts[(group & mask).bit_count()] += freq
            row = tuple(sum(min(k, m) * f for m, f in enumerate(amounts))
                        for k in (1, 2, 3))
            low = list(map(min, low, row))
            paid = sum(x * w for x, w in zip(row, price))
            assert paid >= target
            if paid == target:
                tight.append(rows.index(row))
        assert tuple(low) == floors
        assert sorted(tight) == ([0, 2, 3] if extra else [0, 1, 2, 3])
    return dict(demands=len(demands), covers_per_order=count, tight_indices=sorted(tight))


def quadratic_graph(j):
    rows, b, (a, pair, triple) = quadratic(j)
    graph, src, t = Graph(), [], 5 * j
    for two, three in ((9 * t, 3), (9, 3 * t)):
        sink = graph.path(three)[0]
        mid = graph.path(two, sink)[0]
        src.extend(graph.path(2, top)[0] for top in (mid, mid, sink))
    x, y = graph.path(pair)[0], graph.path(triple)[0]
    src.extend(graph.path(e, top)[0] for e, top in [(a - 8, x), (2, x)] + 3 * [(2, y)])
    dst = [graph.path(e)[1] for e in (3, 11 * t + 7, 4 * t + 17, a + 2 * pair + 3 * triple + 2)]
    blocks = [(range(3), [0, 1]), (range(3, 6), [2]), (range(6, 11), [3])]
    assert len(graph.forward) == 174 * j + 45
    assert sum(map(len, graph.forward)) == 174 * j + 41
    variants = [covers(graph, src, dst, blocks, rows, b, (7, 1, 1), extra)
                for extra in (False, True)]
    return dict(j=j, vertices=len(graph.forward), corners=rows, minima=b, variants=variants)


def degree_three_graph(m):
    rows, b, (a, pair, triple), h, d, slots = tree_parameters(m)
    graph = Graph()
    tail = graph.path(5)[0]
    src = [graph.path(2, tail)[0] for _ in range(2)]
    sink = graph.path(1)[0]
    mid = graph.path(6, sink)[0]
    src.extend(graph.path(2, top)[0] for top in (mid, mid, sink))
    tail = graph.path(pair - 2)[0]
    src.extend(graph.path(e, tail)[0] for e in (a - 8, 2))
    sink = graph.path(triple)[0]
    mid = graph.path(2, sink)[0]
    src.extend(graph.path(2, top)[0] for top in (mid, mid, sink))
    dst = [graph.path(e)[1] for e in (11, 3, 13, h[2] + 2)]
    for i, j in enumerate((0, 2, 5, 7)):
        graph.arc(dst[i], src[j])
        if i:
            graph.arc(dst[i - 1], src[j])
    graph.check_tree()
    assert len(graph.forward) == 27 + (h[0] + h[2] + 5) // 2
    blocks = [(range(2), [0]), (range(2, 5), [1, 2]), (range(5, 10), [3])]
    check = covers(graph, src, dst, blocks, rows, b, (3, 1, 1))
    return dict(m=m, vertices=len(graph.forward), corners=rows, minima=b,
                minimum_slots=d, two_bit_slots=slots, check=check)


def check_levels(d, base, n, target, levels):
    """Exhaust count vectors for all candidate slot counts below the radix."""
    checked = 0
    for slots in range(d, base, d):
        feasible = 0
        # Zero residue combines empty and full choices. Both large weights vanish.
        for residues in combinations_with_replacement([0] + levels, slots):
            checked += 1
            if (sum(residues) - slots * target) % n:
                continue
            feasible += 1
            assert all(residues.count(s) == slots // d for s in levels)
        assert feasible == 1
    return checked


def radix(d, base):
    assert d >= 3 and d % 2 and base >= 2 * d and base % d == 0
    n = 2 * d * base ** d
    levels = [2 * d * base ** i for i in range(d)]
    t = 2 * sum(base ** i for i in range(d))
    assert sum(levels) == t * d and 0 < t < n and t % (2 * d) == 2
    weights = [b - a for a, b in zip([0] + levels, levels + [n])] + [4 * n, 3 * n]
    assert all(a > 0 and a % (2 * d) == 0 for a in weights)
    total, x, y = sum(weights), 4 * n + t, 4 * n - t
    assert total == 8 * n == x + y and gcd(x, 2 * d) == 2
    p = 2 * total + 1
    reverse = sum(7 * a + 5 for a in weights)
    first, later = 3 * (y * p + total) - reverse, 3 * x * p - reverse
    gap = later - first
    assert gap % 2 == 0 and gap > 0 and first - gap - 8 > 8
    uniform = [F(d - j, d) for j in range(d + 1)] + [1, 0]
    binary = [F(t, n)] * (d + 1) + [1, 0]
    assert F(t, n).denominator == d * base ** d
    # For z = k-1 each f_k changes slope at 2a and crosses r_k at a.
    points = {0, 1, 8 * n - 1, 8 * n}
    for a in weights:
        points.update((a, 2 * a))
    for z in sorted(points):
        f = [4 * a + 2 + 3 * min(z + 1, 2 * a + 1) for a in weights]
        r = [7 * a + 5 for a in weights]
        bg = first if z == 0 else later
        floor = bg + sum(map(min, f, r))
        for means in (uniform, binary):
            cost = bg + sum(v + q * (u - v) for q, u, v in zip(means, f, r))
            if z in (0, 8 * n):
                assert floor == 3 * p * (y if z == 0 else x)
                assert cost * p == (p + 1) * floor
            else:
                assert floor >= 3 * (x * p - total)
                assert cost <= floor + 3 * (x - 1)
                assert cost * p < (p + 1) * floor
    uniform_mean = mean_bits([F(1, d)] * d)
    assert uniform_mean > 2 and uniform_mean >= (d - 1).bit_length()
    checked = check_levels(d, base, n, t, levels)
    return dict(minimum_slots=d, radix=base, total_small_weight=n, small_target=t,
                cap_breakpoints=len(points), level_counts_checked=checked,
                minimum_slot_mean=str(uniform_mean), two_bit_witness_slots=d * base ** d)


def main():
    if not __debug__:
        raise RuntimeError("Checks require assertions")
    check_dyadics()
    js = [j for j in range(4, 1003, 2) if j % 3 != 2]
    for j in js:
        quadratic(j)
    ms = range(4, 25)
    for m in ms:
        tree_parameters(m)
    report = dict(rounding=check_rounding(),
                  quadratic_formula_cases=len(js), tree_formula_cases=len(ms),
                  example=example(), quadratic_graphs=[quadratic_graph(j) for j in (4, 6)],
                  trees=[degree_three_graph(m) for m in (4, 5)],
                  radix_checks=[radix(d, b) for d, b in ((3, 12), (5, 15), (7, 14), (9, 18))])
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
