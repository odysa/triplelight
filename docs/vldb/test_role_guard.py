"""Compare both lifts, early regret and guarded selection against literal raw FIFOs."""

from collections import Counter, defaultdict
from itertools import product
import json
import unittest

from bench.vldb.crj.oracle import cut, graph
from .role_guard import Cursor, Guard, Selection
from .role_guard_cases import lag, collision
from .role_prefixes import Mask, Projection
from .test_role_prefixes import _closure, _embedding, _raw, require


class Lifts:
    def __init__(self, root, adjacency, classes, opposite, tapes):
        self.role = classes[root]
        tape = tapes[self.role]
        self.image, _ = _embedding(root, adjacency, classes, opposite, tape, set(), None)
        self.high = [0]*(len(tape.steps)+1)
        self.low = []
        for i, a in enumerate(self.image):
            self.high[a] = i
            if len(self.low) <= a:
                self.low.append(i)
        self.low[-1] = self.high[-1]
        self.tape = tape
        self.opposite = opposite

    def direct(self, z):
        cursor = Cursor(self.tape.steps, self.opposite)
        while not cursor.exhausted() and not cursor.direct(z):
            cursor.advance()
        return cursor.depth


class Audit:
    def __init__(self, g, pairs, plus, inverse, extra, mask, literal):
        self.model = Projection(g, pairs, plus=plus, inverse=inverse, other_predicates=extra,
                                mask=mask, literal=True, seats=None if literal else 0)
        m = self.model
        self.literal = literal
        self.raw = _raw(g, pairs, plus, inverse, None if literal else 0)
        self.exposures = {}
        self.guarded = {}
        sources, targets = g.orient(inverse)
        roots = [{p[d] for p in pairs if self.raw[p] != cut.FREE} for d in range(2)]
        self.tapes = (
            {x: Lifts(x, sources, m.source, m.target, m.forward) for x in roots[0]},
            {y: Lifts(y, targets, m.target, m.source, m.reverse) for y in roots[1]},
        )

    def cuts(self, stats):
        for (x, y), cert in self.raw.items():
            if cert == cut.FREE:
                continue
            f, r = self.tapes[0][x], self.tapes[1][y]
            immediate = self.model.certs[f.role, r.role]
            witnesses = []
            if self.literal:
                a, b = f.tape.labels, r.tape.labels
                witnesses = [(a[v], b[v]) for v in a.keys() & b.keys()]
            guarded = cut.Certificate.witnesses(f.direct(y), r.direct(x), witnesses)
            self.guarded[x, y] = guarded
            raw_ends = cert.points[-1][0], cert.points[0][1]
            image = f.image[raw_ends[0]], r.image[raw_ends[1]]
            early = immediate.points[-1][0], immediate.points[0][1]
            actual = guarded.points[-1][0], guarded.points[0][1]
            for d in range(2):
                require(early[d] <= image[d] <= actual[d] <= image[d]+1, "gate threshold")
            self.exposures[x, y] = [range(early[d]+1, image[d]+1) for d in range(2)]
            exact = True
            for i, j in product(range(len(f.low)), range(len(r.low))):
                require(guarded.decided(i, j) == cert.decided(f.low[i], r.low[j]),
                        "earliest lift changed")
                exact &= immediate.decided(i, j) == cert.decided(f.high[i], r.high[j])
                stats["cut_pairs"] += 1
            require(exact == (early == image), "wrong latest-lift condition")
            stats.update(demands=1, failed_latest=int(not exact))

    def schedule(self, sequence, stats):
        raw = Clocks()
        compressed = Clocks()
        maxima = Counter()
        exposures = defaultdict(set)
        charge = 0
        for x, y in sequence:
            cert = self.raw[x, y]
            if cert == cut.FREE:
                continue
            s, t = self.model.key(x, y)
            delta = raw.pay(cert, x, y)
            compressed.pay(self.model.certs[s, t], s, t)
            increments = []
            for d, role, root in ((0, s, x), (1, t, y)):
                key = d, role
                image = self.tapes[d][root].image[raw.depth[d, root]]
                increase = max(0, image-maxima[key])
                maxima[key] += increase
                increments.append(increase)
                exposures[key].update(self.exposures[x, y][d])
            h = max(increments)
            require(h <= delta, "projected progress")
            charge += h
            debt = sum((maxima-compressed.depth).values())
            union = sum(sum(level <= maxima[key] for level in values)
                        for key, values in exposures.items())
            require(compressed.rounds+debt <= charge+union, "exposure inequality")
            stats.update(prefixes=1, excess=int(compressed.rounds > raw.rounds),
                         nonempty_union=int(union > 0))
        return raw.rounds, compressed.rounds, charge, debt, union

    def weighted(self, left, right, truth, stats):
        plan = Selection(self.model, left, right)
        expected = sum(w*v for x, w in left for y, v in right if truth[x, y])
        selected = set(plan.left.ids()), set(plan.right.ids())
        engine = Guard(self.model, self.literal)
        raw, filtered = Clocks(), Clocks()
        total = plan.diagonal
        for x, y in product(plan.left.weight, plan.right.weight):
            raw.pay(self.raw[x, y], x, y)
            if x in selected[0] and y in selected[1]:
                due = plan.charge(x, y)
                if due is not None:
                    decision = engine.resolve(x, y)
                    require(decision == truth[x, y], "wrong selected verdict")
                    if decision:
                        total += due
                    filtered.pay(self.guarded[x, y], *self.model.key(x, y))
                    require(engine.rounds == filtered.rounds, "cursor versus gate staircase")
            debt = Counter()
            for direction in (0, 1):
                for root in selected[direction]:
                    t = self.tapes[direction].get(root)
                    if t is not None:
                        key = direction, t.role
                        lag = raw.depth[direction, root] - t.low[filtered.depth[key]]
                        debt[key] = max(debt[key], lag)
            require(engine.rounds+sum(debt.values()) <= raw.rounds, "selected prefix debt")
            stats["weighted_prefixes"] += 1
        retired = Guard(self.model, self.literal)
        require(retired.total(plan) == total == expected and retired.rounds == engine.rounds
                and not retired.forward, "wrong retirement or payment")
        stats.update(products=1, strict=int(engine.rounds < raw.rounds),
                     raw_rounds=raw.rounds, guard_rounds=engine.rounds)


class Clocks:
    def __init__(self):
        self.rounds = 0
        self.depth = Counter()

    def pay(self, cert, x, y):
        f, r = self.depth[0, x], self.depth[1, y]
        count = min(max(0, u-f, v-r) for u, v in cert.points)
        self.depth[0, x] += count
        self.depth[1, y] += count
        self.rounds += count
        return count


def exhaustive():
    ids = range(3)
    pairs = list(product(ids, repeat=2))
    stats = Counter()
    left = [(1, 0), (2, 7), (0, 2), (1, 3), (2, 5)]
    right = [(2, 11), (1, 7), (0, 13), (1, 8)]
    for bits in range(1 << len(pairs)):
        g = graph.Graph(ids, [edge for i, edge in enumerate(pairs) if bits & (1 << i)])
        for plus, inverse, literal in product((False, True), repeat=3):
            reach = _closure(g, inverse)
            truth = {(x, y): (x, y) in reach or (x == y and not plus) for x, y in pairs}
            for cells, live in product((False, True), ("charge", "global", "predicate")):
                extra = ((2, 1, 2),) if live == "global" else ()
                simulation = Audit(g, pairs, plus, inverse, extra, Mask(cells, live), literal)
                simulation.cuts(stats)
                for order in (pairs, list(reversed(pairs)), pairs[::2]+pairs[1::2]+pairs[::3]):
                    simulation.schedule(order, stats)
                simulation.weighted(left, right, truth, stats)
    return stats


def mapped(recipe, width, plus, literal):
    rows, left, right = recipe(width)
    edges = [(s, t) for s, p, t in rows if p == 0]
    other = [triple for triple in rows if triple[1] != 0]
    g = graph.Graph({v for edge in edges for v in edge}, edges)
    pairs = [(s, t) for s, u in left if u for t, v in right if v]
    audit = Audit(g, pairs, plus, False, other, Mask(False, "global"), literal)
    reach = _closure(g, False)
    truth = {(x, y): (x, y) in reach or (x == y and not plus) for x, y in pairs}
    stats = Counter()
    audit.cuts(stats)
    audit.weighted(left, right, truth, stats)
    return audit, pairs, stats


class GuardTests(unittest.TestCase):
    def test_exhaustive(self):
        self.assertEqual(exhaustive(), dict(cut_pairs=7643872, demands=184320, excess=64,
                                          failed_latest=12944, guard_rounds=122904,
                                          nonempty_union=83140, prefixes=614400, products=24576,
                                          raw_rounds=135156, strict=8412, weighted_prefixes=221184))

    def test_sharp(self):
        for k in (2, 3, 8, 32, 128):
            for literal in (False, True):
                audit, pairs, stats = mapped(lag, k, False, literal)
                self.assertEqual(audit.schedule(pairs, stats), (k+2, 2*k+1, k+2, 0, k-1))
                self.assertEqual(stats["guard_rounds"], k+2)

    def test_collisions_choose_both_axes(self):
        for k in (2, 3, 8):
            for plus, literal in product((False, True), repeat=2):
                record, _, _ = mapped(collision, k, plus, literal)
                _, left, right = collision(k)
                plan = Selection(record.model, left, right)
                self.assertEqual((len(plan.left.ids()), len(plan.right.ids())),
                                 (3, 3) if plus else (4, 5))

    def test_absence_and_empty_axis(self):
        bags = [(0, 2), (1, 3), (2, 7)]
        pairs = list(product(range(3), repeat=2))
        for known in (True, False):
            g = graph.Graph([0, 1], [], predicate_known=known)
            model = Projection(g, pairs, plus=False, literal=True)
            self.assertEqual(Guard(model).total(Selection(model, bags, bags)), 13)
            self.assertEqual(Guard(model).total(Selection(model, [], bags)), 0)


if __name__ == "__main__":
    print(json.dumps(exhaustive(), sort_keys=True, indent=2))
