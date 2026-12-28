"""Check the fourfold uncertainty construction using actual ordered FIFO replies."""

from collections import deque, namedtuple
from fractions import Fraction
from itertools import permutations, product
import json


if not __debug__:
    raise RuntimeError("run with assertions enabled")


def graph(n, edges):
    out = [[] for _ in range(n)]
    inc = [[] for _ in range(n)]
    for u, v in edges:
        assert 0 <= u < n and 0 <= v < n
        out[u].append(v)
        inc[v].append(u)
    rows = tuple(tuple(sorted(row)) for row in out + inc)
    assert all(len(set(row)) == len(row) for row in rows)
    return rows[:n], rows[n:]


class Tape:
    """One oriented role. Only a returned neighbor can mark the seed positive."""

    def __init__(self, rows, root):
        self.rows = rows
        self.root = root
        self.todo = deque([root])
        self.positive = set()
        self.pos = self.paid = 0

    def step(self):
        v = self.todo[0]
        row = self.rows[v]
        self.paid += 1
        if self.pos == len(row):
            self.pos = 0
            return self.todo.popleft(), None
        u = row[self.pos]
        self.pos += 1
        if u != self.root and u not in self.positive:
            self.todo.append(u)
        self.positive.add(u)
        return v, u


Run = namedtuple("Run", "steps paid trace answers")


def run(g, order, mixed):
    roots = {}
    trace, answers = [], []

    def role(side, v):
        key = side, v
        if key not in roots:
            roots[key] = Tape(g[side], v)
        return roots[key]

    for x, y in order:
        f, r = role(0, x), role(1, y)
        local = []
        while True:
            hit = y in f.positive or x in r.positive
            if mixed and not f.positive.isdisjoint(r.positive):
                hit = True
            if hit or not f.todo or not r.todo:
                answers.append(hit)
                break
            local.append((f.step(), r.step()))
        trace.append(tuple(local))
    steps = tuple(map(len, trace))
    paid = tuple(roots[key].paid for key in sorted(roots))
    assert sum(paid) == 2 * sum(steps)
    return Run(steps, paid, tuple(trace), tuple(answers))


def check_overlap(p, q):
    common = sum(min(x, y) for x, y in zip(p.paid, q.paid, strict=True))
    assert common >= max(sum(p.steps), sum(q.steps))
    excess = sum(q.paid) - common
    assert 2 * sum(q.steps) >= sum(p.steps) + excess
    return excess


Side = namedtuple("Side", "head pad low active shadow core high tail")


def side(start, h, ell):
    degrees = []
    d = h - ell

    def take(count, degree):
        assert count >= 0 and degree > 0
        a = start + len(degrees)
        degrees.extend([degree] * count)
        return tuple(range(a, a + count))

    s = Side(
        take(ell - 1, 4 * d + 4),
        (take(h - 3, 1), take(h - 2, 1)),
        (take(d, 2 * ell - 1), take(d, 2 * ell - 1)),
        take(2, h + ell - 1),
        take(2, h + ell - 2),
        take(2, h),
        (take(d, 2 * ell - 1), take(d, 2 * ell - 1)),
        take(ell - 1, 4 * d + 4),
    )
    width = 6 * h - 2 * ell - 1
    ids = s.head + s.pad[0] + s.pad[1] + pool(s) + s.core + s.tail
    assert len(degrees) == len(ids) == width
    assert sorted(ids) == list(range(start, start + width))
    return s, tuple(degrees)


def pool(s):
    return s.low[0] + s.low[1] + s.active + s.shadow + s.high[0] + s.high[1]


def gadget(h, ell, mask):
    if any(type(v) is not int for v in (h, ell, mask)):
        raise ValueError("integer parameters required")
    if h < 3 or not 1 <= ell <= h - 2 or not 0 <= mask < 16:
        raise ValueError("require H >= 3, 1 <= L <= H-2, 0 <= mask < 16")
    w = 6 * h - 2 * ell - 1
    left, dl = side(0, h, ell)
    right, dr = side(w, h, ell)
    a, b = left.core
    x, y = right.core
    center = ((a, y), (b, x), (a, x))
    edges = list(center)
    aux = []
    for rev, src, dst in ((False, left, right), (True, right, left)):
        def arc(u, v, *, transposed=rev):
            return (v, u) if transposed else (u, v)

        for v in src.head + src.tail:
            edges.extend(arc(v, u) for u in pool(dst))
        for i in range(2):
            core, active, shadow = src.core[i], dst.active[i], dst.shadow[i]
            edges.extend(arc(core, u) for u in dst.pad[i])
            aux.append(arc(core, active))
            hard = (mask >> (2 * rev + i)) & 1
            first, second = (active, shadow) if hard else (shadow, active)
            edges.extend(arc(u, first) for u in src.low[i])
            edges.extend(arc(u, second) for u in src.high[i])
    edges.extend(aux)
    assert all(u < w <= v for u, v in edges)
    assert len(edges) == 4*h - 3 + 8*(h-ell) + 16*(ell-1)*(h-ell+1)
    g = graph(2*w, edges)
    assert tuple(map(len, g[0])) == dl + (0,) * w
    assert tuple(map(len, g[1])) == (0,) * w + dr
    p = center + tuple(aux)
    q = tuple(aux) + (center[2], center[0], center[1])
    assert len(set(p)) == 7 and set(p) == set(q)
    assert all(v in g[0][u] and u in g[1][v] for u, v in p)

    def ranks(u, v):
        return g[0][u].index(v) + 1, g[1][v].index(u) + 1

    assert tuple(ranks(*e) for e in center) == ((h, h), (h, h), (h-1, h-1))
    for j, e in enumerate(aux):
        k = h if mask >> j & 1 else ell
        pair = h - 2 + j % 2, k
        assert ranks(*e) == (pair if j < 2 else pair[::-1])
        s, t = (left, right) if j < 2 else (right, left)
        i = j % 2
        row = g[int(j < 2)][t.active[i]]
        assert (row[ell-1] == s.core[i]) == (k == ell)
        assert (s.low[i][0] in row) == (k == h)
    return g, p, q


def compare_rows(g, other, ell):
    changed = 0
    for a, b in zip(g, other, strict=True):
        for row, alt in zip(a, b, strict=True):
            assert len(row) == len(alt)
            stop = ell - 1
            assert row[:stop] == alt[:stop]
            assert row[::-1][:stop] == alt[::-1][:stop]
            if row != alt:
                assert row[stop] != alt[stop]
                assert row[-ell] != alt[-ell]
                changed += 1
    return changed


def simulate(g, p, q):
    rp, rq = run(g, p, False), run(g, q, False)
    assert run(g, p, True) == rp and run(g, q, True) == rq
    assert all(rp.answers) and all(rq.answers)
    assert check_overlap(rp, rq) > 0
    return rp, rq


def check_parameters(h, ell):
    initial, p, q = gadget(h, ell, 0)
    reference, easy = simulate(initial, p, q)
    assert reference.steps == (h, h, 0, 0, 0, 0, 0)
    assert easy.steps == (ell, ell, ell, ell, h-1-ell, 1, 1)
    rows_checked = 0
    for mask in range(16):
        g, p1, q1 = gadget(h, ell, mask)
        assert (p, q) == (p1, q1)
        diff = compare_rows(initial, g, ell)
        assert diff == mask.bit_count() * (2 + 2*(h-ell))
        rows_checked += 2 * len(g[0])
        rp, rq = simulate(g, p, q)
        assert rp == reference
        if mask == 15:
            assert rq.steps == (h-2, h-1, h-2, h-1, 1, 1, 1)
            assert sum(rq.steps) == 4*h - 3
            assert sum(easy.steps) == h + 3*ell + 1
            assert sum(easy.steps) < sum(rq.steps) < 4 * sum(easy.steps)
    return rows_checked

def union(blocks):
    """Copies use consecutive disjoint ID ranges. Rebuild both adjacency orders."""
    edges, p, q = [], [], []
    base = 0
    for g, before, after in blocks:
        for v, row in enumerate(g[0]):
            edges.extend((base + v, base + u) for u in row)
        p.extend((base + v, base + u) for v, u in before)
        q.extend((base + v, base + u) for v, u in after)
        base += len(g[0])
    return graph(base, edges), p, q


def check_copies(n, h, ell):
    assert type(n) is int and n > 0
    blocks = (gadget(h, ell, 0), gadget(h, ell, 15))
    g0, p, q = union([blocks[0]] * n)
    reference = run(g0, p, False)
    costs = {}
    a, b = h + 3*ell + 1, 4*h - 3
    for bits in range(1 << n):
        g, p1, q1 = union(blocks[bits >> i & 1] for i in range(n))
        assert (p1, q1) == (p, q)
        compare_rows(g0, g, ell)
        rp, rq = simulate(g, p, q)
        assert rp == reference and sum(rp.steps) == 2*h*n
        costs[bits] = sum(rq.steps)
        assert costs[bits] == n*a + bits.bit_count()*(b-a)

    # Group actual replays by every subset of fully disclosed switch bits.
    ratios = {}
    for selected in range(1 << n):
        classes = {}
        for bits, cost in costs.items():
            classes.setdefault(bits & selected, []).append(cost)
        t = selected.bit_count()
        for fixed, group in classes.items():
            assert len(group) == 1 << (n-t)
            assert min(group) == n*a + fixed.bit_count()*(b-a)
            assert max(group) - min(group) == (n-t)*(b-a)
        ratio = max(Fraction(max(c), min(c)) for c in classes.values())
        assert ratio == Fraction(n*a + (n-t)*(b-a), n*a)
        ratios[t] = str(ratio)
    return {
        "H": h, "L": ell, "n": n,
        "distinct_round_totals": sorted(set(costs.values())),
        "worst_interval_ratio_by_bits_read": [ratios[i] for i in range(n+1)],
    }


def check_small_graphs():
    # Nonempty path closure is independent of the FIFO and the query order.
    n = 3
    ends = tuple(product(range(n), repeat=2))
    menus = (
        ((0, 1), (0, 2), (1, 2)),
        ((0, 0), (0, 1), (2, 0)),
        ((0, 1), (1, 0), (1, 1)),
        ((0, 2), (1, 2), (1, 0)),
        ((1, 1), (1, 2), (0, 2)),
    )
    checked = matching = differing = 0
    for menu, mixed in product(menus, (False, True)):
        histories = {}
        for bits in range(1 << len(ends)):
            edges = {e for i, e in enumerate(ends) if bits >> i & 1}
            g = graph(n, edges)
            degree = tuple(map(len, g[0] + g[1]))
            closure = set(edges)
            for k in range(n):
                closure |= {(u, v) for u, v in ends
                            if (u, k) in closure and (k, v) in closure}
            runs = []
            for order in permutations(menu):
                result = run(g, order, mixed)
                assert result.answers == tuple(e in closure for e in order)
                runs.append(result)
            for i, p in enumerate(runs):
                key = i, degree, p.trace, p.answers
                observations = []
                for q in runs:
                    spills = check_overlap(p, q) > 0
                    observations.append((sum(q.steps), spills, () if spills else q.trace))
                    checked += 1
                prev = histories.setdefault(key, observations)
                if prev is observations:
                    continue
                for (a, out_a, ta), (b, out_b, tb) in zip(prev, observations, strict=True):
                    matching += 1
                    assert max(a, b) < 4 * min(a, b)
                    assert out_a == out_b
                    if not out_a:
                        assert ta == tb
                    if a != b:
                        assert out_a and out_b
                        differing += 1
    assert differing > 0
    return {
        "order_pair_checks": checked,
        "prior_history_matches": matching,
        "matches_with_different_cost": differing,
    }


def main():
    invalid = [(2, 1, 0), (4, 0, 0), (7, 6, 0), (5, 2, -1),
               (5, 2, 16), (True, 1, 0), (6, 2.0, 3)]
    for params in invalid:
        try:
            gadget(*params)
        except ValueError:
            continue
        raise AssertionError(params)
    sizes = [(h, ell) for h in range(3, 10) for ell in range(1, h-1)]
    sizes += [(16, 7), (32, 30), (64, 16), (128, 1)]
    rows = sum(check_parameters(h, ell) for h, ell in sizes)
    result = {
        "schema": "paired-uncertainty-v1",
        "invalid_inputs_rejected": len(invalid),
        "parameter_pairs": len(sizes),
        "four_switch_settings_checked": 16*len(sizes),
        "oriented_rows_compared": rows,
        "three_vertices": check_small_graphs(),
        "disjoint_copies": check_copies(5, 12, 3),
        "one_copy": [check_copies(1, h, ell) for h, ell in ((3, 1), (64, 16), (128, 1))],
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
