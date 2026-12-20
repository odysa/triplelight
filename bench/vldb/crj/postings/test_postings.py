"""Disjoint-role, EOL, cycle, matching, expenditure and premature-stop controls."""
import copy
from itertools import product
import unittest

from ..oracle.graph import Graph, LimitExceeded, offline
from ..oracle.replay import simulate
from .check import compare, replay
from .model import Prices, run
from .refine import Limits, Profile


def sinks(n, short=False):
    starts = range(n)
    hub = n
    targets = range(2 * n + 1, 3 * n + 1)
    leaves = range(n + 1, 2 * n + 1)
    fan = range(3 * n + 1, 6 * n + 1)
    edges = [(s, hub) for s in starts] + [(hub, v) for v in leaves]
    for i, t in enumerate(targets):
        edges.extend((s, t) for s in (fan if not short or i == 0 else [fan[i]]))
    return Graph(range(6 * n + 1), edges), list(zip(starts, targets))


class Counterexamples(unittest.TestCase):
    def test_memo_cost_is_unbounded(self):
        for n in (3, 8, 32):
            graph, pairs = sinks(n)
            for meeting in (False, True):
                result, answers = compare(graph, pairs, True, False, meeting)
                self.assertFalse(any(answers.values()))
                self.assertEqual(result["memo"]["paid"], 4 * n + 1 + n * (2 * n + 3))
                self.assertEqual(result["union"]["paid"], 8 * n + 2)
                self.assertEqual(result["bound"]["lower"], 4 * n + 1)
                self.assertTrue(result["bound"]["exact"])

    def test_free_logical_replay_can_be_quadratic(self):
        for n in (3, 8, 32):
            graph, pairs = sinks(n, short=True)
            result, _ = compare(graph, pairs, True, False, False)
            self.assertEqual(result["memo"]["events"], 10 * n)
            self.assertEqual(result["union"]["events"], 2 * n * n + 7 * n + 1)
            self.assertEqual(result["union"]["paid"], 8 * n + 2)
            self.assertEqual(result["bound"]["lower"], 4 * n + 1)

    def test_reuse_first_can_buy_more(self):
        graph = Graph([0, 1], [(0, 0), (0, 1), (1, 0)])
        result, _ = compare(graph, [(0, 1), (0, 0), (1, 1)], True, False, False)
        self.assertEqual((result["memo"]["paid"], result["union"]["paid"]), (7, 8))

    def test_weighted_one_cell_and_ties(self):
        graph = Graph([0], [])
        for cost in (1, 2, 10**8):
            prices = Prices(price=lambda key: cost if key[0] == "r" else 1)
            row, _ = compare(graph, [(0, 0)], True, False, True, prices=prices)
            self.assertEqual(row["union"]["paid"], 2 if cost == 1 else 1)
            self.assertEqual((row["memo"]["paid"], row["bound"]["lower"]), (1 + cost, 1))

    def test_exact_from_closed_lists_without_refinement(self):
        n = 32
        edges = [(s, t) for s in range(n) for t in range(n) if s != t] + [(n, n)]
        graph = Graph(range(n + 1), edges)
        pairs = [(s, t) for s in range(n) for t in (s, n)]
        result, _ = compare(graph, pairs, True, False, False, limits=Limits(extra=0))
        bound = result["bound"]
        self.assertEqual((bound["lower"], bound["upper"], bound["closure_vertices"]), (n**2, n**2, n))
        self.assertEqual(bound["extra_events"], 0)

    def test_budget_and_nonexistent_graph(self):
        graph = Graph([1], [], predicate_known=False)
        rows, answers = compare(graph, [(1, 1), (2, 2), (1, 2)], False, False, True)
        self.assertEqual(list(answers.values()), [True, False, False])
        self.assertEqual(rows["bound"]["upper"], 0)
        self.assertIsNone(rows["union"]["ratio"])
        graph = Graph([1, 2], [(1, 2)])
        row, _ = compare(graph, [(1, 2)], True, False, False, limits=Limits(passes=0))
        self.assertFalse(row["bound"]["exact"])
        self.assertIsNone(row["union"]["ratio"])
        with self.assertRaises(LimitExceeded):
            compare(graph, [(1, 2)], True, False, False, limits=Limits(events=1))
        for cost in (False, 0, -1, 1 << 64):
            with self.assertRaises(ValueError):
                Prices(price=lambda _: cost).cost(("f", 0, None))
        with self.assertRaises(OverflowError):
            compare(graph, [(1, 2)], True, False, False, prices=Prices(price=lambda _: 1 << 63))

    def test_strict_v1_trace(self):
        graph = Graph(range(3), [(0, 1)])
        rows = [(0, 0), (0, 1), (0, 2), (1, 2)]
        for mode in ("paired", "meeting"):
            raw = simulate(graph, rows, False, False, mode)
            for prefix in ("", "memo-"):
                trace = dict(copy.deepcopy(raw), strategy=prefix + mode)
                self.assertEqual(replay(graph, trace)["positive"], 2)
            for field in ("events", "decisions", "zero"):
                mixed = copy.deepcopy(raw)
                mixed[field].pop()
                with self.assertRaises(ValueError):
                    replay(graph, mixed)
            raw["events"][0][0] = True
            with self.assertRaisesRegex(ValueError, "incorrect events"):
                replay(graph, raw)


class Purchases:
    """Extract ordered fresh cells from delivered events independently of counters."""

    def __init__(self, streams):
        self.streams = streams
        self.order = {}

    def event(self, _round, _s, _t, role, cursor, _value):
        key = self.streams[role, cursor.root][cursor.length - 1]
        self.order[key] = None

    def zero(self, *_):
        pass

    def decide(self, *_):
        pass

    def finish(self):
        pass


def lazy(streams, cells):
    """Keep no delivery progress. Stop each pivot at the first certifiable cache."""
    bought = {}

    def end(row):
        return next((i for i, token in enumerate(row) if token not in bought), len(row))

    for (s, t), cert in cells.items():
        f, r = streams["f", s], streams["r", t]
        while True:
            i, j = end(f), end(r)
            if cert.decided(i, j):
                break
            bought[f[i]] = bought[r[j]] = None
    return list(bought)


class Invariance(unittest.TestCase):
    def test_ordered_purchases_with_maximal_lazy_shortcuts(self):
        arcs = list(product(range(3), repeat=2))
        for mask in range(512):
            graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask & (1 << i)])
            for inverse in (False, True):
                streams = {}
                for role, adjacency in zip("fr", graph.orient(inverse)):
                    for root in range(3):
                        p = Profile(role, root, adjacency, Prices(), set())
                        p.extend(12)
                        self.assertTrue(p.cursor.done)
                        streams[role, root] = p.keys
                for plus in (False, True):
                    reference = offline(graph, arcs, plus, inverse)
                    for meeting in (False, True):
                        cells = reference.meeting if meeting else reference.one_sided
                        log = Purchases(streams)
                        result = run(graph, arcs, plus, inverse, meeting=meeting, advance=True, audit=log)
                        self.assertEqual(result.answers, reference.decisions)
                        self.assertEqual(list(log.order), lazy(streams, cells))
