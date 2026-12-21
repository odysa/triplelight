"""Exhaustive independent checks using enumerated affine images and explicit layers."""

from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from random import Random
import unittest

from .role_admission import Admission
from .role_costs import require


def closure(rows):
    values = {0}
    for y in rows:
        values.update([x ^ y for x in values])
    return values


def images(domain, width):
    return {frozenset(v >> 1 for v in closure((x << 1 | 1 for x in subset)) if v & 1)
            for subset in combinations(domain, width+1)}


def replay(width, jobs, prices, events):
    costs = [sum(c for path, c in zip(jobs, prices, strict=True) if not set(path) <= image)
             for image in images(range(4), width)]
    b = min(costs)
    state = Admission(width, b)
    wide = set()
    lifted = 0
    layers = [set() for _ in range(b)]
    codes = {}
    for j, x in events:
        if j in wide:
            continue
        cost = prices[j]
        y = x << 1 | 1
        old = state.code.encode(x)
        blocked = [s for s in layers if y not in closure(s)]
        value = state.visit(x, cost)
        require(not state.broken, "valid promise rejected")
        expected = old is None and len(blocked) >= cost
        require(expected == (value is None), "incorrect forced decision")
        if expected:
            wide.add(j)
            lifted += cost
            for s in blocked[:cost]:
                s.add(y)
        else:
            codes[x] = value
        rows = state.prices.rows
        require(sum(c for _, c in rows) == lifted, "price loss")
        for t, base in enumerate(layers, 1):
            require(closure(base) == closure(v for v, c in rows if c >= t), "wrong span")
        for term, code in codes.items():
            require(state.code.encode(term) == code and state.code.decode(code) == term,
                    "old key changed")
    require(b <= lifted <= (width+2)*b, "outside sharp guarantee")
    return int(b and lifted == (width+2)*b)


def exhaustive():
    counts = Counter()
    for x, y, z, t in product(range(4), repeat=4):
        jobs = [(x, y), (z,), (t,)]
        for costs in product((1, 2), repeat=3):
            for width in (0, 1, 2):
                for events in ([(0, x), (1, z), (2, t), (0, y)],
                               [(0, y), (2, t), (0, x), (1, z)]):
                    tight = replay(width, jobs, costs, events)
                    counts.update(n=1, tight=tight)
    return counts


class PriceChecks(unittest.TestCase):
    def test_exhaustion(self):
        rows = exhaustive()
        self.assertEqual(rows["n"], 12288)
        self.assertGreater(rows["tight"], 0)

    def test_interleaved(self):
        rng = Random(1964)
        for _ in range(256):
            jobs = [[rng.randrange(4) for _ in range(rng.randrange(1, 5))]
                    for _ in range(rng.randrange(1, 9))]
            costs = [rng.randrange(1, 6) for _ in jobs]
            events = [(i, x) for i, job in enumerate(jobs) for x in job]
            rng.shuffle(events)
            replay(rng.randrange(3), jobs, costs, events)

    def test_all_widths(self):
        for width in range(64):
            model = Admission(width, 1)
            values = [0] + [1 << i for i in range(width+1)]
            for x in values:
                for _ in range(3):
                    self.assertIsNone(model.visit(x, Fraction(1, 3)))
            self.assertEqual(sum(c for _, c in model.prices.rows), width+2)
            self.assertFalse(model.broken)
            for x in values[:-1]:
                self.assertIsNotNone(model.visit(x, 1))
            self.assertIsNone(model.visit(values[-1], 1))
            self.assertTrue(model.broken)

    def test_zero_budget(self):
        model = Admission(1, 0)
        self.assertEqual([model.visit(x) for x in (15, 2, 15, 3)], [0, 1, 0, None])
        self.assertTrue(model.broken)
        self.assertEqual(model.visit(15), 0)
