"""Counterexamples, weighted cover rows and bounded state."""
from itertools import product
import unittest

from ..oracle.graph import Graph, LimitExceeded, offline
from .guard_checks import _options
from .guards import exact
from .relay import RESIDUAL, run
from .relay_checks import blind, gap, weights
from .relay_cover import cover


class Propagation(unittest.TestCase):
    def test_quad_gap_and_degree_two(self):
        for name in ("dense", "decoy"):
            checked = gap(name, 8)
            self.assertEqual(checked["relay"], 172)
            self.assertEqual(checked["assist"], 194 if name == "decoy" else 28)
        self.assertEqual(gap("fan", 8)["head"], 7)
        self.assertEqual(gap("binary", 6)["relay"], 168)
        self.assertEqual(blind(3, 4)["summed_minimum_search"], 54)

    def test_a_guard_without_contact_is_mandatory_in_the_row(self):
        # The unseen source 1 -> 0 can seal both negatives after three
        # events. Neither root in the first demand contacts it.
        g = Graph(range(8), [(1, 0)] + [(v, t) for v in range(4, 8) for t in (2, 3)])
        rows = [(0, 2), (1, 3)]
        exact_cost = exact(g, rows, True, False, guard="union", relay="arrival")
        self.assertEqual(exact_cost.cost, 3)
        self.assertEqual(exact_cost.lengths, {("f", 0): 0, ("f", 1): 3, ("r", 2): 0, ("r", 3): 0})
        ledger = []
        result = cover(g, iter(rows), True, False, ((0, 1), (2, 3)), guards=True,
                       tariff=lambda role, root, _: 1 if (role, root) == ("f", 1) else 5,
                       charge=lambda d, row: ledger.append((d, row)))
        self.assertIn(("f", 1, 1), ledger[0][1])
        self.assertEqual((result.cost, result.dual, result.guarded), (3, 3, 1))

    def test_positive_cycles_and_star(self):
        graph = Graph([0, 1, 2], [(0, 1), (1, 0), (2, 0), (1, 1)])
        rows = [(1, 1), (0, 0), (1, 2), (2, 2), (3, 3), (1, 2)]
        for inverse, plus in product((False, True), repeat=2):
            truth = offline(graph, rows, plus, inverse).decisions
            for mode in RESIDUAL:
                _, observed = run(graph, rows, plus, inverse, mode)
                self.assertEqual(truth, observed)
            output = []
            result = cover(graph, iter(rows), plus, inverse, (range(4), range(4)),
                           answer=lambda s, t, ok: output.append((s, t, ok)), guards=True)
            self.assertEqual(output, [(s, t, truth[s, t]) for s, t in rows])
            self.assertEqual(result.requests, len(rows))

    def test_weighted_rows_intersect_every_feasible_prefix_plan(self):
        # Exhaustive literal proof predicate on one cyclic two-by-two.
        g = Graph(range(3), [(0, 1), (1, 0), (1, 2)])
        pairs = [(0, 1), (0, 2), (1, 2), (1, 1)]
        axes = [("f", 0), ("f", 1), ("r", 1), ("r", 2)]
        options = [_options(v, g.forward if r == "f" else g.reverse) for r, v in axes]
        for head in (False, True):
            ledger = []
            out = cover(g, iter(pairs), True, False, ((0, 1), (1, 2)),
                        contact="head" if head else "arrival", tariff=weights,
                        charge=lambda d, row: ledger.append(row))
            best = None
            for vector in product(*options):
                state = dict(zip(axes, vector, strict=True))

                def hit(role, root, peer, goal):
                    contact = state[role, root][3 if head else 1]
                    return (state[role, root][1] >> goal & 1 or
                            contact >> peer & 1 and state[role, peer][1] >> goal & 1)

                if not all(hit("f", s, 1-s, t) or hit("r", t, 3-t, s)
                           or state["f", s][1] & state["r", t][1] for s, t in pairs):
                    continue
                prices = {(r, v, k): weights(r, v, k) for (r, v), prefix in state.items()
                          for k in range(1, prefix[0]+1)}
                self.assertTrue(all(any(key in prices for key in tokens) for tokens in ledger))
                cost = sum(prices.values())
                best = cost if best is None else min(cost, best)
            self.assertLessEqual(out.dual, best)
            self.assertLessEqual(best, out.cost)

    def test_unknown_domains_bad_prices_and_event_cap(self):
        g = Graph(range(2), [(0, 1)])
        args = (g, [(0, 1)], True, False)
        with self.assertRaises(ValueError):
            cover(*args, ((0,), ()))
        for kwargs in (dict(tariff=lambda *_: False), dict(tariff=lambda *_: 0),
                       dict(contact="transitive"), dict(limit=-1)):
            with self.assertRaises(ValueError):
                cover(*args, ((0,), (1,)), **kwargs)
        with self.assertRaises(LimitExceeded):
            cover(*args, ((0,), (1,)), limit=1)
        empty = cover(g, iter(()), True, False, ((), ()))
        self.assertEqual((empty.cost, empty.dual), (0, 0))
