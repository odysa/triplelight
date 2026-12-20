"""Rising bids, never-revoked credits, and phase-only lower bounds."""
import copy
from itertools import product
import json
from types import SimpleNamespace
import unittest

from ..oracle.graph import Graph
from .balance_report import report
from .balanced import Phases, lower, predict, verify
from .dispatch import validate
from .model import Prices
from .report import RESULTS, lines


class RisingPrices(unittest.TestCase):
    def test_funding_at_an_earlier_price_stays_valid(self):
        book, residual = Phases(), {}
        prices = Prices(beta=1, price=book.at.__getitem__)
        def bid(k, left, right):
            book.open(k, k)
            f, r = SimpleNamespace(delivery=1), SimpleNamespace(delivery=1)
            return book.fund(prices, residual, left, right, f, r)
        self.assertEqual(bid(1, "x", "z"), 2)
        self.assertEqual(bid(2, "x", "r"), 1)
        self.assertEqual(residual["r"], 1)
        for k in (3, 4):
            book.open(k, k)
        self.assertEqual(bid(5, "f", "r"), 3)
        self.assertEqual((book.at["r"], book.at["f"], residual["f"]), (3, 3, 0))
        for k in range(6, 10):
            book.open(k, k)
        self.assertEqual(bid(10, "f", "t"), 1)
        self.assertEqual((book.at["f"], book.at["t"], residual["t"]), (3, 4, 3))

    def test_preflight_and_no_future_knowledge(self):
        graph = Graph(range(12), [(0, 1)])
        free = [(i, i) for i in range(2, 12)]
        for demands, top in ((free, 0), ([(0, 1)] + free, 1), (free + [(0, 1)], 4)):
            stats, answers = predict(graph, demands, False, False, True)
            self.assertTrue(all(answers.values()))
            self.assertEqual(stats["alpha_max"], top)
            optimum = int(bool(top))
            verify(stats, len(demands), optimum, optimum)

    def test_phase_envelope_uses_both_dimensions(self):
        caps = [(1, 1, 4), (2, 3, 13), (3, 8, 22), (4, 14, 26)]
        plans = [(u, e) for u in range(27) for e in range(u, 27)
                 if all(j*u + min(e, m*u) >= y for j, m, y in caps)]
        for a, b in product(range(7), repeat=2):
            self.assertEqual(lower(caps, a, b), min(a*u + b*e for u, e in plans))

    def test_recompute_and_reject_invalid_phase_or_probes(self):
        folder = RESULTS / "balanced"
        self.assertEqual(report(RESULTS), json.loads((folder / "report.json").read_bytes()))
        rows = lines(folder / "wdbench.jsonl")
        ledger = json.loads((folder / "dispatch.json").read_bytes())
        for key in ("alpha_max", "alpha", "dual", "funded"):
            invalid = copy.deepcopy(ledger)
            invalid["runs"][0][key] += 1
            with self.assertRaises(ValueError):
                validate(invalid, rows, balanced=True)
        unit = lines(RESULTS / "wdbench.jsonl")[-1]
        args = max(unit["sources"], unit["targets"]), unit["bound"]["lower"], unit["prefix_opt"]
        verify(rows[-1]["union"], *args)
        for index in range(4):
            stats = copy.deepcopy(rows[-1]["union"])
            stats["phase_bid"][-1][index] = 0
            with self.assertRaises(ValueError):
                verify(stats, *args)
