"""Check the sparse solver against all maps, not against another implication graph."""

from collections import Counter
from itertools import combinations, combinations_with_replacement, product
import json
import random
import unittest

from bench.vldb.crj.oracle import cut, graph
from .role_lifts import strict_lifts
from .role_prefixes import Mask, Projection


def staircases(left, right):
    """All upward-closed sets containing the terminal row and column."""
    for seq in combinations_with_replacement(range(right+1), left):
        heights = (*reversed(seq), 0)
        yield cut.Certificate(tuple((a, b) for a, b in enumerate(heights)
                                    if a == 0 or b < heights[a-1]))


def feasible(axes, jobs, pins, maps):
    for axis, (short, long) in axes.items():
        vals = maps[axis]
        if len(vals) != short+1 or not 0 <= vals[0] <= vals[-1] <= long:
            return False
        if any(a >= b for a, b in zip(vals, vals[1:])):
            return False
    if any(not lo <= maps[key][x] <= hi for key, x, lo, hi in pins):
        return False
    for i, j, before, after in jobs:
        for a, x in enumerate(maps[0, i]):
            for b, y in enumerate(maps[1, j]):
                if before.decided(x, y) != after.decided(a, b):
                    return False
    return True


def check(axes, jobs, pins, totals):
    choices = [combinations(range(n+1), m+1) for m, n in axes.values()]
    success = []
    for vectors in product(*choices):
        totals["candidates"] += 1
        data = dict(zip(axes, vectors, strict=True))
        if feasible(axes, jobs, pins, data):
            success.append(data)
    totals["instances"] += 1
    totals["possible"] += bool(success)
    totals["solutions"] += len(success)
    solved = strict_lifts(axes, jobs, pins)
    if not success:
        if solved is not None:
            raise ArithmeticError("impossible family accepted")
        return
    if solved is None:
        raise ArithmeticError("admitted family rejected")
    candidate = {axis: tuple(solved[axis](x) for x in range(m+1))
                 for axis, (m, _) in axes.items()}
    if not feasible(axes, jobs, pins, candidate):
        raise ArithmeticError("reconstruction")
    for axis in axes:
        operation = max if axis[0] else min
        for a, x in enumerate(candidate[axis]):
            if x != operation(item[axis][a] for item in success):
                raise ArithmeticError("wrong extremal lift")


def exhaustive():
    totals = Counter()
    for f, r in product(range(4), repeat=2):
        for u, v in product(range(f+1), range(r+1)):
            axes = {(0, 0): (u, f), (1, 0): (v, r)}
            for raw, projected in product(staircases(f, r), staircases(u, v)):
                check(axes, [(0, 0, raw, projected)], [], totals)
    return totals


def coupled():
    rng = random.Random(14)
    totals = Counter()
    for _ in range(512):
        axes = {key: (1, 2) for key in product((0, 1), repeat=2)}
        jobs, pins = [], []
        for i, j in axes:
            raw, reduced = (rng.choice(list(staircases(n, n))) for n in (2, 1))
            jobs.append((i, j, raw, reduced))
        for key in axes:
            if rng.randrange(3) == 0:
                x, y = sorted(rng.choices(range(3), k=2))
                pins.append((key, rng.randrange(2), x, y))
        check(axes, jobs, pins, totals)
    return totals


class LiftTests(unittest.TestCase):
    def test_examples(self):
        x, y, t, s, v = range(5)
        edges = [(s, x), (s, y), (s, t), (v, y)]
        g = graph.Graph(range(5), edges)
        pairs = [(s, t), (s, y)]
        projected = Projection(g, pairs, literal=True, mask=Mask(False, "global"))
        raw = graph.offline(g, pairs, True, False)
        axes = {}
        jobs = []
        for a, b in pairs:
            for direction, adjacency in enumerate(g.orient(False)):
                ident = (a, b)[direction]
                key = projected.key(a, b)[direction]
                tapes = (projected.forward, projected.reverse)[direction]
                axes[direction, ident] = (len(tapes[key].steps),
                                          graph.complete(ident, adjacency, 100).length)
            jobs.append((a, b, raw.meeting[a, b], projected.certs[projected.key(a, b)]))
        self.assertEqual(axes[0, s], (3, 7))
        self.assertEqual(strict_lifts(axes, jobs[:1])[0, s](1), 3)
        self.assertIsNone(strict_lifts(axes, jobs[:1], [((0, s), 1, 1, 1)]))
        self.assertEqual(strict_lifts(axes, jobs[1:])[0, s](1), 1)
        self.assertIsNone(strict_lifts(axes, jobs))

    def test_sparse_scale(self):
        n, m = 10**18, 10**12
        lengths = {(d, 0): (m, n) for d in range(2)}
        before = cut.Certificate.witnesses(n, n, [(n-7, n-8)])
        after = cut.Certificate.witnesses(m, m, [(m-6, m-7)])
        pins = [((d, 0), a, x, x) for d in range(2) for a, x in ((0, 0), (m, n))]
        result = strict_lifts(lengths, [(0, 0, before, after)], pins)
        self.assertIsNotNone(result)
        self.assertEqual(result[0, 0](m-6), n-7)
        self.assertEqual(result[1, 0](m-8), n-9)
        self.assertLessEqual(sum(len(l.jumps) for l in result.values()), 10)

    def test_invalid_lengths(self):
        self.assertIsNone(strict_lifts({(0, 1): (4, 3)}, []))
        with self.assertRaises(ValueError):
            strict_lifts({(1, 0): (1, 1)}, [], [((1, 0), 1, 0, 2)])

    def test_small(self):
        self.assertEqual(exhaustive(), dict(instances=2369, candidates=16393,
                                           possible=1037, solutions=4940))
        self.assertEqual(coupled(), dict(instances=512, candidates=41472,
                                        possible=125, solutions=676))


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=exhaustive(), coupled=coupled()), sort_keys=True, indent=2))
