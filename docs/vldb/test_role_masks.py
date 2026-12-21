"""Literal intersection equivalence under ordered first-role and terminal masks."""

from collections import Counter
from itertools import product
import unittest

from bench.vldb.crj.oracle import graph
from .role_arrays import Plane, ROW, audit
from .role_prefixes import Mask, Projection, costs
from .test_role_prefixes import _closure, _embedding, _raw, clipped, require


def _history(events):
    history = [frozenset()]
    for _, neighbor in events:
        old = history[-1]
        history.append(old if neighbor is None else old | {neighbor})
    return history


def _axis(roots, adjacency, owner, target, tapes, excluded):
    for root in roots:
        if owner[root] not in tapes:
            continue
        tape = tapes[owner[root]]
        image, raw = _embedding(root, adjacency, owner, target, tape, excluded, None)
        raw_sets = _history(raw)
        projected_sets = _history(tape.steps)
        yield root, [(hits, projected_sets[i]) for i, hits in zip(image, raw_sets, strict=True)]


def _literal(g, pairs, plus, inverse, extra, mask, expected, baseline, weights, stats):
    model = Projection(g, pairs, plus=plus, inverse=inverse, literal=True, mask=mask,
                       other_predicates=extra)
    require(model.answers == expected, "wrong verdict")
    left, right = weights
    count = sum(left[s] * right[t] for (s, t), ok in expected.items() if ok)
    require(model.folded_count(left, right) == count, "lost multiplicity")
    optimum, work = costs(model.certs)
    require(optimum <= baseline, "literal cost increase")
    stats["batches"] += 1
    stats["strict"] += optimum < baseline
    stats["paired_events"] += work

    f, r = g.orient(inverse)
    endpoints = left.keys() | right.keys()
    xs = dict(_axis(left, f, model.source, model.target, model.forward, endpoints))
    ys = dict(_axis(right, r, model.target, model.source, model.reverse, endpoints))
    for s, t in pairs:
        if g.free(s, t, plus) is not None:
            continue
        stats["cuts"] += len(xs[s]) * len(ys[t])
        for a, projected_a in xs[s]:
            for b, projected_b in ys[t]:
                require(a.isdisjoint(b) == projected_a.isdisjoint(projected_b),
                        "an intersection changed at a mapped cut")


def exhaustive():
    domain = range(3)
    pairs = list(product(domain, repeat=2))
    weights = ({0: 2, 1: 3, 2: 1}, {0: 5, 1: 7, 2: 4})
    modes = [Mask(cells, live) for cells in (False, True)
             for live in ("charge", "global", "predicate")]
    stats = {mode: Counter() for mode in modes}
    for bits in range(1 << len(pairs)):
        g = graph.Graph(domain, [pair for j, pair in enumerate(pairs) if bits & (1 << j)])
        for plus, inverse in product((False, True), repeat=2):
            closure = _closure(g, inverse)
            truth = {(s, t): (s, t) in closure or (s == t and not plus) for s, t in pairs}
            optimum = costs(_raw(g, pairs, plus, inverse, None))[0]
            for extra in ((), ((2, 1, 2),)):
                for mode in modes:
                    _literal(g, pairs, plus, inverse, extra, mode, truth, optimum, weights, stats[mode])
    return stats


class MaskTests(unittest.TestCase):
    def test_packed_terminals(self):
        plane = Plane()
        for n in range(1093):
            plane.add(n % 19 == 3 or 63 <= n < 72 or 1021 <= n < 1030)
        bounds = [0, 2, 5, 60, 64, 66, 111, 413, 512, 1024, 1089, 1093]
        for begin in bounds:
            for end in (i for i in bounds if i >= begin):
                expected = [n - begin for n in range(begin, end)
                            if n % 19 == 3 or 63 <= n < 72 or 1021 <= n < 1030]
                self.assertEqual(list(plane.marked(begin, end - begin)), expected)

    def test_unsigned_array_reconstruction(self):
        top = (1 << 64) - 1
        rows = [(0, 42, x) for x in range(3, 90)] + [(0, top, x) for x in range(3, 90)]
        rows += [(y, 12, top) for y in (4, 5, 65)] + [(top, 1, 0)]
        data = b"".join(ROW.pack(*row) for row in rows)
        result = audit(data)
        self.assertEqual(result["triples"], 178)
        self.assertEqual(result["forward"]["planes"]["global"]["bits"], 86)
        self.assertEqual(result["forward"]["planes"]["global"]["ones"], 1)
        self.assertEqual(result["forward"]["planes"]["predicate"]["ones"], 0)
        with self.assertRaises(ValueError):
            audit(data + data[:24])
        with self.assertRaises(ValueError):
            audit(data + data[-24:])

    def test_all_raw_prefix_cuts(self):
        totals = {"charge": (1328, 35684), "global": (1508, 35252), "predicate": (1516, 35244)}
        for mask, counts in exhaustive().items():
            strict, paid = totals[mask.continuation]
            self.assertEqual(counts, dict(batches=4096, cuts=1543488, strict=strict,
                                          paired_events=paid))

    def test_many_cells_but_few_first_arrivals(self):
        for k in (2, 4, 32):
            n = k * k
            root = n + 2 * k
            edges = [(root, x) for x in range(n)]
            edges += [(x, n + x // k) for x in range(n)]
            edges += [(n + k + x % k, x) for x in range(n)]
            g = graph.Graph(range(root + 1), edges)
            for live in ("charge", "global", "predicate"):
                for cells, needed in ((True, n), (False, 2 * k - 1)):
                    model = Projection(g, [(root, n)], mask=Mask(cells, live), literal=True)
                    steps = model.forward[model.source[root]].steps
                    self.assertEqual(steps.index((model.source[root], None)), needed)
                    self.assertTrue(model.answers[root, n])

    def test_exteriors_survive_terminal_omissions(self):
        g, pairs = clipped(16)
        for live, cells in product(("charge", "global", "predicate"), (False, True)):
            for seats in (1, 2):
                model = Projection(g, pairs, mask=Mask(cells, live), seats=seats)
                self.assertEqual(costs(model.certs), (4, 4))

    def test_overlap_can_beat_literal_by_any_factor(self):
        # y,z,x share only one role per pair. Neither private row meets the other.
        for k in (1, 8, 256):
            y, z, x, v, u = 0, 1, 2 * k + 2, 2 * k + 3, 2 * k + 4
            edges = [(v, y), (v, x), (z, u), (x, u)]
            for i in range(k):
                a, b = i + 2, i + 2 + k
                edges += [(v, a), (b, u), (a, a), (b, b)]
            g = graph.Graph(range(u + 1), edges)
            for cells, live in product((False, True), ("charge", "global", "predicate")):
                mask = Mask(cells, live)
                combined = Projection(g, [(v, u)], mask=mask)
                literal = Projection(g, [(v, u)], mask=mask, literal=True)
                self.assertEqual(costs(combined.certs), (2, 2))
                self.assertEqual(costs(literal.certs), (2 * k + 4, 2 * k + 4))

    def test_empty_seed_and_last_dead_neighbor(self):
        g = graph.Graph(range(3), [(0, 1)])
        for cells in (False, True):
            for live, expected in (("charge", 3), ("global", 3), ("predicate", 2)):
                m = Projection(g, [(0, 2), (1, 1)], mask=Mask(cells, live),
                               other_predicates=[(1, 1, 2)])
                self.assertEqual(len(m.forward[m.source[0]].steps), expected)
                self.assertEqual(m.forward[m.source[1]].steps, [(m.source[1], None)])
                self.assertFalse(any(m.answers.values()))


if __name__ == "__main__":
    unittest.main()
