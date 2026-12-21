"""Exhaust fixed-target page exchange costs against shortest paths on small permutations."""
from collections import deque
from itertools import combinations, permutations
import unittest

from output_schedule import Trace
from pool_model import pooled, swaps, target


def distances(n):
    start = tuple(range(n))
    dist = {start: 0}
    transitions = list(combinations(start, 2))
    pending = deque([start])
    while pending:
        current = pending.popleft()
        for i, j in transitions:
            after = list(current)
            after[i], after[j] = after[j], after[i]
            key = tuple(after)
            if key not in dist:
                dist[key] = dist[current] + 1
                pending.append(key)
    return dist


class Model(unittest.TestCase):
    def test_fixed_destination_is_exact_and_votes_are_two_competitive(self):
        count = 0
        for n in range(1, 8):
            graph = distances(n)
            for width in range(1, n + 1):
                opt = {}
                starts = range(n - width + 1)
                for perm, distance in graph.items():
                    for s in starts:
                        opt.setdefault((perm[s:s + width], s), distance)
                for chain in permutations(range(n), width):
                    costs = [swaps(chain, s) for s in starts]
                    selected = target(chain, n)
                    self.assertLessEqual(costs[selected], 2 * min(costs))
                    for s in starts:
                        self.assertEqual(costs[s], opt[chain, s])
                        count += 1
        self.assertEqual(count, 32100)

    def test_two_can_be_tight(self):
        source = (1, 3, 2)
        self.assertEqual(target(source, 4), 0)
        self.assertEqual([swaps(source, i) for i in [0, 1]], [2, 1])

    def test_frame_larger_than_one_pool_and_nonmoving(self):
        with self.assertRaises(ValueError):
            pooled(Trace((0,), (6171+36,)), n=13)
        counters, copies = pooled(Trace((0, 1), (61, 71)), n=2)
        self.assertEqual(counters["runs"], 1)
        self.assertEqual(copies, dict(inserted=132, moved=0, swaps=0, stationary=2, total=132))

    def test_oversized_run(self):
        counters, _ = pooled(Trace(tuple(range(10)), (512+36,) * 10), n=5)
        self.assertEqual(counters["oversized"], 2)
        self.assertEqual(counters["runs"], 3)

    def test_tiny_interleavings(self):
        for order in permutations(range(6)):
            trace = Trace(order, (58, 390, 908, 72, 1171, 58))
            for count in (4, 5, 7):
                counters, _ = pooled(trace, n=count, limit=2)
                self.assertLessEqual(counters["peak_pages"], count)
                self.assertLessEqual(counters["peak_active"], 2)
                self.assertEqual(counters["runs"], 6 - len(trace.edges())
                                 + counters["oversized"] + counters["pressure"])
