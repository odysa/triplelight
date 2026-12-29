"""Offline finite checks. No checkout, storage engine or external packages required."""

import argparse
from collections import defaultdict
from functools import lru_cache
from itertools import combinations, product
from math import inf, prod
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oracle import certificate, dense, policy, scan, steps, successor, traverse
from support_dp import select_columns, solve as supported_plan
from transfer import check_variants


def powers(values):
    return tuple(tuple(x for j, x in enumerate(values) if mask >> j & 1)
                 for mask in range(1 << len(values)))


def closure(ids, graph, skip_loops=False):
    """Positive transitive closure by actual edges. Include no reflexive seeds."""
    rows = {x: set(ids).intersection(set().union(*graph[x])) for x in ids}
    if skip_loops:
        for x in ids:
            rows[x].discard(x)
    for x in ids:
        for targets in rows.values():
            if x in targets:
                targets.update(rows[x])
    return tuple(x for x in ids if x in rows[x])


def execution(ids, graph):
    events, required = dense(ids, graph)
    exact = traverse(ids, graph)
    basic = traverse(ids, graph, exact=False)
    assert exact.events == basic.events == events
    assert exact.survivors == basic.survivors == closure(ids, graph)
    # Check ordered injection, including gaps and fixed-order early stops.
    stream = iter(basic.calls)
    for x, b, y, cost in exact.calls:
        for v, a, z, other in stream:
            if (x, y) == (v, z):
                assert a <= b and cost <= other
                break
        else:
            raise AssertionError("missing probe")
    for x in ids:
        row = graph[x]
        order = tuple(range(len(row)))
        reference = tuple(steps(row, required[x]))
        calls = tuple((b, y, c) for subject, b, y, c in exact.calls if x == subject)
        assert tuple((b, y) for b, y, _ in calls) == reference
        assert calls == tuple(policy(row, required[x], order, 0))
    return events, required


def minimum(wrong, same):
    """Cover all inconsistent worlds using any subset of actual probe responses."""
    # Eliminate redundant probes and force any sole witness before branching.
    @lru_cache(None)
    def solve(left):
        if not left:
            return 0
        masks = {left & mask for mask in same.values()}
        masks.discard(left)
        candidates = [v for v in masks if not any(w != v and w & v == w for w in masks)]
        prefix = [left]
        for mask in candidates:
            prefix.append(prefix[-1] & mask)
        assert not prefix[-1]
        forced, suffix, remaining = 0, left, left
        for i in reversed(range(len(candidates))):
            if prefix[i] & suffix:
                remaining &= candidates[i]
                forced += 1
            suffix &= candidates[i]
        if forced:
            return forced + solve(remaining)
        first = left & -left
        return 1 + min(solve(mask) for mask in candidates if not mask & first)
    out = solve(wrong)
    solve.cache_clear()
    return out


def plans(ids, graph, required, free=()):
    chosen = []
    for x in ids:
        prior = [(a, b) for v, a, b in free if v == x]
        gaps, extra = certificate(graph[x], required[x], prior)
        chosen.extend((x, a, b) for a, b in gaps + extra)
    return chosen


def supported_bound(n, k, q, s):
    if n == 1:
        assert 0 <= s <= q
        return
    h = k * (n - 1)
    assert 0 < s <= q
    assert (q - s) * h <= n * s or (q - s) * (h + 1) <= (2 * n - 3) * s
    assert k * q <= (k + 2) * s
    if s == h:
        assert q - s <= n
    if n >= 3:
        assert q - s <= 2 * n - 3


class Worlds:
    """Explicit input alphabet. No structural certificate formula inside the minimizer."""

    def __init__(self, sources, objects, k):
        self.k = k
        self.ids = tuple(sorted(set(sources) & set(objects)))
        self.probes = {q: defaultdict(int) for q in product(sources, range(k), objects)}
        self.graphs, self.classes = [], defaultdict(int)
        self.legal = 0
        for rows in product(powers(objects), repeat=k * len(sources)):
            graph = {x: rows[i*k:(i+1)*k] for i, x in enumerate(sources)}
            bit = 1 << len(self.graphs)
            self.graphs.append(graph)
            events = dense(self.ids, graph)[0]
            self.classes[events] |= bit
            if all(any(row) for row in graph.values()) and set().union(*rows) == set(objects):
                self.legal |= bit
            for (x, a, b), groups in self.probes.items():
                groups[successor(graph[x][a], b)] |= bit
        self.all = (1 << len(self.graphs)) - 1

    def observations(self, graph):
        return {(x, a, b): groups[successor(graph[x][a], b)]
                for (x, a, b), groups in self.probes.items()}

    def check(self, stride=1):
        ids = self.ids
        tested = known = 0
        menu = tuple(self.probes)
        for j in range(0, len(self.graphs), stride):
            graph = self.graphs[j]
            events, req = execution(ids, graph)
            wrong = self.all ^ self.classes[events]
            same = self.observations(graph)
            for free in ((), (menu[j % len(menu)],)):
                uncovered = wrong
                for query in free:
                    uncovered &= same[query]
                plan = plans(ids, graph, req, free)
                assert minimum(uncovered, same) == len(plan)
                if not free:
                    cold = len(plan)
                for query in plan:
                    uncovered &= same[query]
                assert not uncovered
            if self.legal & (1 << j):
                s = minimum(wrong & self.legal, same)
                supported_bound(len(ids), self.k, cold, s)
                if len(ids) > 1:
                    support = supported_plan(graph, req)
                    assert len(support) == s
                    possible = wrong & self.legal
                    for query in support:
                        possible &= same[query]
                    assert not possible
                known += 1
            tested += 1
        return tested, known

    def weakened(self, graph, transform):
        """Minimum when some recorded event detail is forgotten."""
        classes = 0
        target = transform(graph, dense(self.ids, graph)[0])
        for i, other in enumerate(self.graphs):
            if transform(other, dense(self.ids, other)[0]) == target:
                classes |= 1 << i
        return minimum(self.all ^ classes, self.observations(graph))


def sharpness():
    for n in (2, 3, 4, 5, 11, 24):
        ids = tuple(range(n))
        for k in range(1, 9):
            h = k * (n - 1)
            # When requirements are arbitrary the finite DFS sharpening fails.
            graph = {x: (ids[1:] if x == 0 else (0,),) + ((),) * (k - 1) for x in ids}
            mask = {x: ids[1:] if x == 0 else (0, 1) for x in ids}
            assert len(plans(ids, graph, mask)) == h + 2 * n - 2
            assert len(supported_plan(graph, mask)) == h
            for kind in ("A", "B") if n > 2 else ("A",):
                edges = {x: (0,) for x in ids}
                if kind == "A":
                    edges[1] = ids[1:]
                    plan = [(x, a, 1) for x in ids if x != 1 for a in range(k)]
                else:
                    edges[0], edges[n - 1] = ids, (n,)
                    plan = [(x, a, int(x != n - 1)) for x in ids[1:] for a in range(k)]
                    plan.append((0, 0, 0))
                graph = {x: tuple(tuple(y for y in row if (x + y) % k == a)
                                  for a in range(k)) for x, row in edges.items()}
                _, req = execution(ids, graph)
                q = len(plans(ids, graph, req))
                assert q == (h + n if kind == "A" else h + 2 * n - 2)
                assert len(plan) == (h if kind == "A" else h + 1)
                # Independent lower bound: every occupied gap, plus the legal
                # loop deletion in B. The latter has no gap witness.
                g = sum(len(certificate(graph[x], req[x]).gaps) for x in ids)
                assert g == h
                if kind == "B":
                    assert len(edges[0]) > 1 and 0 in edges[1] and 0 in req[0]
                supported_bound(n, k, q, len(plan))
                assert len(supported_plan(graph, req)) == len(plan)
                # Check the explicit upper certificate by filling every optional
                # cell. Under support, a hit can also be forced by an only neighbor.
                objects = set().union(*edges.values())
                possible = {(x, a): set(objects) for x in ids for a in range(k)}
                witnessed = set()
                for x, a, b in plan:
                    y = successor(graph[x][a], b)
                    possible[x, a].difference_update(z for z in objects if b <= z < y)
                    if y < inf:
                        witnessed.add((x, y))
                union = {x: set().union(*(possible[x, a] for a in range(k))) for x in ids}
                for x in ids:
                    for y in req[x]:
                        if y not in edges[x]:
                            assert y not in union[x]
                        else:
                            assert ((x, y) in witnessed or union[x] == {y}
                                    or sum(y in row for row in union.values()) == 1)


def worst_cache(row, required, order, b):
    """Maximize cost over all choices of b losers, allowing adversarial eviction."""
    path = tuple(steps(row, required))

    @lru_cache(None)
    def go(j, held):
        if j == len(path):
            return 0
        r, expected = path[j]
        cost, y, replies = scan(row, r, order, held, False)
        assert y == expected
        if replies is None:
            return cost + go(j + 1, held)
        if j + 1 == len(path):
            return cost
        return cost + max(go(j + 1, subset) for subset in combinations(replies, b)
                          if any(v == y and (a, v) not in subset for a, v in replies))
    answer = go(0, ())
    go.cache_clear()
    return answer


def policies(row, required):
    k = len(row)
    orders = tuple(range(k)), tuple(reversed(range(k)))
    plan = certificate(row, required)
    g, h = len(plan.gaps), len(plan.extra)
    q = g + h
    path = tuple(steps(row, required))
    assert len(path) <= q <= k * len(path)
    grouped = 0
    for order in orders:
        events = tuple(policy(row, required, order))
        assert tuple((r, y) for r, y, _ in events) == path
        grouped += sum(c for _, _, c in events)
    assert grouped <= (k + 1) * q
    for b in range(k):
        worst = []
        for order in orders:
            chosen = sum(c for _, _, c in policy(row, required, order, b))
            cost = worst_cache(row, required, order, b)
            positions = sum(next(i for i, a in enumerate(order, 1) if r in row[a])
                            for _, r in plan.extra)
            assert q <= chosen <= cost <= (k - b) * g + positions
            worst.append(cost)
        assert sum(worst) <= 2 * (k - b) * g + (k + 1) * h
        twice = max(2 * (k - b), k + 1)
        f, r = worst
        assert (twice - 2) * f + (2 * k - twice) * r <= twice * (k - 1) * q


def stress(extended):
    cases = 0
    for k, m in ((1, 3), (2, 3), (3, 2), (4, 2)):
        masks = powers(tuple(range(m)))
        for row in product(masks, repeat=k):
            for required in masks:
                policies(row, required)
                cases += 1
    rng = Random(154)
    for k in range(2, 9):
        for _ in range(10 if extended else 2):
            row = tuple(tuple(i for i in range(9) if rng.randrange(8) == 0) for a in range(k))
            policies(row, tuple(range(9)))
            cases += 1
        for b in range(k):
            hidden = ((),) * (k - 1) + ((0,),)
            f, r = (sum(c for _, _, c in policy(hidden, (0,), order, b))
                    for order in (tuple(range(k)), tuple(reversed(range(k)))))
            assert (f, r) == (k, 1)
            m = 24
            row = (tuple(range(1, 2*m, 2)),) + ((2*m + 1,),) * (k - 1)
            required = tuple(range(0, 2*m, 2))
            assert len(certificate(row, required).gaps) == m + k - 1
            total = sum(c for _, _, c in policy(row, required, tuple(range(k)), b))
            assert total == k + (m - 1) * (k - b)
            graph = {x: row for x in required}
            _, masks = dense(required, graph)
            assert len(plans(required, graph, masks)) == m * k + m * (m - 1) // 2
            costs = sum(c for mask in masks.values()
                        for _, _, c in policy(row, mask, tuple(range(k)), b))
            assert costs == m * k + m * (m - 1) * (k - b) // 2
    print("row and demand cases with all legal evictions", cases)


def coordinate_checks():
    assert certificate(((),), (2, 1)).gaps == ((0, 1),)
    assert certificate(((3,),), (3, 3, 2, 1)) == certificate(((3,),), (1, 2, 3))
    assert certificate(((3,),), (3, 3)).extra == ((0, 3),)
    for req in ((2, 1), (1, 1)):
        for stream in (steps(((),), req), policy(((),), req, (0,))):
            try:
                list(stream)
            except ValueError as error:
                assert "strictly increasing" in str(error)
            else:
                raise AssertionError("accepted unordered online coordinates")


def suspension():
    ids = (0, 1, 2)
    graph = {0: ((1,), (2,)), 1: ((), ()), 2: ((), ())}
    events, req = execution(ids, graph)
    assert events == (("tree", 0, 1), ("tree", 0, 2))
    assert len(plans(ids, graph, req)) == 6
    for order, restart in (((0, 1), 4), ((1, 0), 3)):
        for budget, expected in ((0, restart), (1, 2), (None, 2)):
            parent = policy(graph[0], req[0], order, budget)
            parent_cost = child_cost = 0
            for x in ids[1:]:
                _, y, cost = next(parent)
                assert x == y
                parent_cost += cost
                child_cost += sum(c for _, _, c in policy(graph[x], req[x], order, budget))
            assert not list(parent)
            assert parent_cost == expected and child_cost == 4


def examples():
    ids = (0, 2)
    graph = {0: ((1, 2), (2,)), 2: ((0,), ())}
    _, req = execution(ids, graph)
    e = traverse(ids, graph)
    assert e.calls == ((0, 0, 1, 2), (0, 2, 2, 1), (2, 0, 0, 1))
    assert len(plans(ids, graph, req)) == 3 and e.survivors == ids
    quotas = (0, 2)
    left, right = ((1, 3), (3,)), ((1, 3), (1,))
    assert tuple(steps(left, quotas)) == tuple(steps(right, quotas))
    assert [len(certificate(row, quotas).gaps) for row in (left, right)] == [3, 4]

    # A partial positive scan must not overwrite a pending minimum.
    arm_order = (0, 1)
    row = ((1, 2), (3,))
    assert list(policy(row, (0, 2, 3), arm_order)) == [(0, 1, 2), (2, 2, 1), (3, 3, 0)]
    row = ((1,), (2,), (3,), (4,))
    orders = ((0, 1, 2, 3), (3, 2, 1, 0))
    assert [sum(c for _, _, c in policy(row, (0, 3, 4), o)) for o in orders] == [11, 7]
    assert len(certificate(row, (0, 3, 4)).gaps) == 4

    # At 2 a self edge after the merge is a physical write, not a protected hit.
    graph = {0: ((2,),), 1: ((1,),), 2: ((0, 2),)}
    assert traverse((0, 1, 2), graph).silent_self == (2,)
    huge = (1 << 64) - 1
    execution((0, huge), {0: ((1, huge), (huge,)), huge: ((), (0,))})
    returned = {0: ((1, 2),), 1: ((0,),), 2: ((1,),)}
    assert ("merge", 2, 1) in execution((0, 1, 2), returned)[0]

    for m in (1, 3, 12):
        ids = tuple(range(3 * m + 1))
        sinks = ids[m + 2::2]
        graph = {x: (sinks if x <= m else (),) for x in ids}
        execution(ids, graph)
        e = traverse(ids, graph)
        for x in range(1, m + 1):
            assert tuple(y for u, _, y, _ in e.calls if x == u) == sinks
        assert not e.survivors

    for n in (3, 8, 30):
        graph = {0: ((1,),), 1: (tuple(range(2, n)),), 2: ((1,),)}
        graph.update({i: (tuple(range(2, i)),) for i in range(3, n)})
        ids = tuple(range(n))
        execution(ids, graph)
        assert len(traverse(ids, graph).calls) == 3*n - 6
        assert len(traverse(ids, graph, False).calls) == (n*n - n + 2) // 2


def panels(extended):
    table = [
        ((0,), (0,), 3, 1),
        ((0, 1), (0, 1), 2, 1),
        ((0, 2), (0, 1, 2), 1, 1),
        ((0, 1, 2), (0, 1, 2), 1, 1),
        ((0, 2, 3), (0, 1, 2, 3), 1, 1 if extended else 97),
    ]
    if extended:
        table += [
            ((0, 1), (0, 1), 3, 1),
            ((0, 1), (0, 1, 2), 2, 1),
            ((0, 2), (0, 1, 2), 2, 1),
            ((1, 2), (0, 1, 2), 2, 1),
            ((0, 1, 2), (0, 1), 2, 1),
        ]
    total = known = 0
    for sources, objects, k, stride in table:
        panel = Worlds(sources, objects, k)
        counts = panel.check(stride)
        total += counts[0]
        known += counts[1]
        if sources == (0, 2, 3):
            graph = {0: ((2, 3),), 2: ((0,),), 3: ((1, 2),)}

            def hide_endpoint(_, trace):
                return tuple((kind, x, None if kind == "merge" else y) for kind, x, y in trace)

            assert panel.weakened(graph, lambda _, trace: trace) == 6
            assert panel.weakened(graph, hide_endpoint) == 5
        elif sources == (0, 1) and objects == sources and k == 2:
            graph = {0: ((0,), ()), 1: ((), (1,))}
            absent = panel.all ^ panel.classes[dense(sources, graph)[0]]
            same = panel.observations(graph)
            for arm in range(k):
                absent &= same[0, arm, 1]
            assert minimum(absent, same) == 2
            assert minimum(absent & panel.legal, same) == 0
        elif sources == (0, 2) and k == 1:
            graph = {0: ((1, 2),), 2: ((0,),)}

            def erase_loops(data, trace):
                multiple = closure(sources, data, skip_loops=True)
                return tuple((kind, x, y) for kind, x, y in trace
                             if kind != "loop" or x not in multiple)

            assert panel.weakened(graph, lambda _, trace: trace) == 3
            assert panel.weakened(graph, erase_loops) == 2
    print("minimum certificates, cold and with one given observation", total)
    print("minimum certificates with known union supports", known)


def extra_checks():
    """Brute force discrete entropy profiles and colored interval histories."""
    profiles = 0
    for k in range(2, 6):
        total = 2 * (k - 1)
        for cuts in combinations(range(1, total + k), k - 1):
            masses = [y - x - 1 for x, y in zip((0, *cuts), (*cuts, total + k))]
            for b in range(k):
                cap = max(2 * (k - b), k + 1) - 2
                if max(masses) <= cap:
                    # For fixed total, minimizing entropy maximizes this product.
                    assert prod(x ** x for x in masses) <= cap ** cap * (total - cap) ** (total - cap)
                    profiles += 1
    print("discrete policy profiles", profiles)
    rng = Random(274)
    for i in range(70):
        m = 2 + i % 6
        columns = [(j, rng.randrange(3)) for j in range(1, m + 1)]
        events = []
        for _ in range(9):
            lo, hi = sorted(rng.sample(range(m + 2), 2))
            events.append((rng.randrange(4), lo, hi, rng.choice((-1, 1))))
        first = i % 3

        def price(selected):
            value = -first if selected else 0
            for x, lo, hi, weight in events:
                if any((lo < t < hi and owner != x) or (weight < 0 and hi == t and owner == x)
                       for t, owner in columns if t in selected):
                    value += weight
            return value

        best, picked = select_columns(columns, events, first, 0)
        assert price(picked) == best == min(map(price, powers(range(1, m + 1))))
    print("interval histories checked against all subsets", 70)


def all_four():
    ids = (0, 1, 2, 3)
    saved = 0
    for graph in product(powers(ids), repeat=4):
        data = {x: (graph[x],) for x in ids}
        execution(ids, data)
        saved += len(traverse(ids, data).calls) < len(traverse(ids, data, False).calls)
    print("labeled four-vertex graphs", 1 << 16, "strict reductions", saved)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true")
    extended = parser.parse_args().extended
    coordinate_checks()
    suspension()
    check_variants()
    examples()
    sharpness()
    panels(extended)
    stress(extended)
    if extended:
        extra_checks()
        all_four()
    print("all checks passed")
