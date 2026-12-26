"""Self-contained all-positive FIFO graphs for the two integer rules."""

from itertools import permutations, product
from math import isqrt
import unittest

from .chain import _observe
from .stream import verify_stream


def _prices(roots, goal, words, reverse, meeting):
    """Buy R first, then every shortest legal positive prefix at that rank."""
    right = set()
    distinct = deliveries = len(reverse)
    for r, (_, arrival) in enumerate(reverse):
        cells, cost = set(), r
        for x, word in zip(roots, words, strict=True):
            if x in right:
                continue
            for key, y in word:
                cells.add(key)
                cost += 1
                if y == goal or (meeting and y in right):
                    break
        distinct = min(distinct, r + len(cells))
        deliveries = min(deliveries, cost)
        if arrival is not None:
            right.add(arrival)
    return distinct, deliveries


def _run(roots, goal, words, reverse, meeting, cap):
    """Replay full positive words until a direct proof or allowed meeting."""
    if cap not in (None, "fixed", "paid"):
        raise ValueError("unknown root count")
    right, seen = set(), set()
    cells, paired = [], []
    paid_roots = r = 0
    for x, word in zip(roots, words, strict=True):
        left = set()
        if x in right:
            continue
        paid_roots += 1
        for key, y in word:
            cells.append(key)
            seen.add(key)
            f, u = len(cells), len(seen)
            buy = r * (r + 1) < f * u
            if cap:
                count = len(roots) if cap == "fixed" else paid_roots
                buy = buy and (r + 1)**2 <= count * u * u
            paired.append(buy)
            if buy:
                arrival = reverse[r][1]
                r += 1
                if arrival is not None:
                    right.add(arrival)
            if y is not None:
                left.add(y)
            if y == goal or x in right or (meeting and left & right):
                break
        else:
            raise AssertionError("fixture requires a positive witness")
    if not cap:
        verify_stream(cells, paired)
    return len(cells), len(seen), r, paid_roots


def _cycle(m, length, extra):
    """Every root pays exactly the same set, in possibly different orders."""
    roots = range(1, m + 1)
    goal = 10_000
    path = list(range(5000, 5000 + length - 1))
    arcs = [(x, x % m + 1) for x in roots]
    arcs.extend(zip([1] + path, path + [goal], strict=True))
    if extra:
        arcs.append((1, 1))
    u = 2 * m + 2 * length - 2 + extra
    arcs.extend((i, goal) for i in range(100, 100 + m * u))
    return roots, goal, arcs


def _direct(ranks):
    """Make opposite arrivals at the supplied ranks without changing F."""
    m, u = len(ranks), ranks[0]
    roots = range(1, m + 1)
    goal = 1000
    path = list(range(500, 500 + m - 1))
    decoys = list(range(200, 200 + (u - 2 * m + 1) // 2))
    arcs = [(x, x - 1 if x > 1 else m) for x in roots]
    arcs.extend((1, x) for x in range(100, 100 + (u - 4 * m + 3) // 2))
    arcs.extend(zip([1] + path, path + [goal], strict=True))
    arcs.extend((x, goal) for x in decoys)
    for j, (a, b) in enumerate(zip(ranks, ranks[1:])):
        arcs.extend((x, path[0] if j == 0 else 1) for x in decoys[:b - a - 2])
    return roots, goal, arcs


class RoundingTests(unittest.TestCase):
    def _positive(self, roots, goal, arcs):
        _, words, reverse = _observe(arcs, roots, goal)
        self.assertTrue(all(word[-1][1] == goal for word in words))
        return roots, goal, words, reverse

    def test_integer_envelope_on_shared_cycles(self):
        for m, extra in product(range(2, 7), (0, 1)):
            graph = self._positive(*_cycle(m, m, extra))
            d, c = _prices(*graph, meeting=True)
            self.assertEqual(d, 4 * m - 2 + extra)
            self.assertEqual(c, m * d)
            f, u, r, _ = _run(*graph, meeting=True, cap=None)
            self.assertEqual((f, u, r), (m * d, d, (1 + isqrt(4 * m * d * d - 3)) // 2))
            if m == 2 and extra:
                self.assertEqual((f, u, r), (14, 7, 10))
                self.assertGreater(r * r, m * d * d)
            for cap in ("fixed", "paid"):
                self.assertEqual(_run(*graph, meeting=True, cap=cap),
                                 (m * d, d, isqrt(m * d * d), m))

    def test_direct_only_counterexamples(self):
        for cap, ranks in ((None, (13, 19)), (None, (43, 61, 75)),
                           ("fixed", (7, 10)), ("fixed", (9, 13, 16)),
                           ("paid", (7, 10))):
            graph = self._positive(*_direct(ranks))
            hits = {}
            for i, (_, y) in enumerate(graph[-1], 1):
                hits.setdefault(y, i)
            self.assertEqual(tuple(hits[x] for x in graph[0]), ranks)
            m, first = len(ranks), ranks[0]
            _, c = _prices(*graph, meeting=False)
            f, u, r, _ = _run(*graph, meeting=False, cap=cap)
            self.assertEqual((f, u, r, c), (m * first + 1, first + 1, ranks[-1], ranks[-1]))
            self.assertGreater(f * f, m * c * c)
            d, c = _prices(*graph, meeting=True)
            f, u, r, _ = _run(*graph, meeting=True, cap=cap)
            self.assertLessEqual((f + r - c)**2, m * c * c)
            if cap:
                self.assertLessEqual((u + r - d)**2, m * d * d)

    def test_cap_uses_the_current_paid_count(self):
        roots, g, arcs = _cycle(2, 2, 1)
        # Root 4 is already known from the opposite search. Root 6000
        # instead sorts after the decoys and pays one event of its own.
        graph = self._positive([*roots, 4], g, arcs + [(4, g)])
        self.assertEqual(_run(*graph, meeting=True, cap="fixed"), (14, 7, 10, 2))
        self.assertEqual(_run(*graph, meeting=True, cap="paid"), (14, 7, 9, 2))
        graph = self._positive([*roots, 6000], g, arcs + [(6000, g)])
        self.assertEqual(_run(*graph, meeting=True, cap="fixed"), (15, 8, 11, 3))
        self.assertEqual(_run(*graph, meeting=True, cap="paid"), (15, 8, 10, 3))

    def test_meeting_with_all_positive_three_vertex_orders(self):
        edges = list(product(range(3), repeat=2))
        for mask in range(1 << len(edges)):
            arcs = [e for i, e in enumerate(edges) if mask & (1 << i)]
            _, words, reverse = _observe(arcs, range(3), 0)
            reachable = [i for i, word in enumerate(words) if word[-1][1] == 0]
            if not reachable:
                continue
            for roots in permutations(reachable):
                graph = roots, 0, [words[i] for i in roots], reverse
                d, c = _prices(*graph, meeting=True)
                for cap in ("fixed", "paid"):
                    f, u, r, paid = _run(*graph, meeting=True, cap=cap)
                    bound = len(roots) if cap == "fixed" else paid
                    self.assertLessEqual((u + r - d)**2, bound * d * d)
                    self.assertLessEqual((f + r - c)**2, bound * c * c)
