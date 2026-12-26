"""Paired hidden worlds, prices, order controls and direct terminal proofs."""

from unittest import TestCase

from .graph import Batch, metadata, walk
from .obligations import MODES, verify
from .visible import run
from .witness import hidden_end, retired, unstable


def _view(graph, rounds, all_degrees):
    # These pairs have fresh ties, no earlier negative publications, and
    # only direct pivot changes before their final tie.
    outbound, incoming = graph.adjacency()
    visible = (metadata((outbound, incoming), 0) if all_degrees else
               tuple((tuple(sorted(t)), tuple(len(t.get(x, ())) for x in (*graph.roots, graph.goal)))
                     for t in (outbound, incoming)))
    f = tuple((root, *cell) for root in graph.roots
              for cell in walk(outbound, root, graph.goal))
    r = tuple(walk(incoming, graph.goal))
    i = rounds - 1
    return visible, f[:i], r[:i], f[i][:-1], r[i][:-1]


class TerminalTests(TestCase):
    def paired(self, worlds, rounds, degrees, meeting):
        a, b = worlds
        self.assertEqual(_view(a, rounds, degrees), _view(b, rounds, degrees))
        results = []
        for world, gains in zip(worlds, ((2, 0), (0, 2))):
            out, runs = verify(world, meeting, 1, 1)
            self.assertEqual(out.strict, 4 * rounds)
            self.assertEqual(len(out.ties), rounds)
            self.assertTrue(all(t.fresh for t in out.ties))
            self.assertTrue(all(not t.f_ok and not t.r_ok for t in out.ties[:-1]))
            self.assertEqual(out.gains("coin"), gains)
            results.append((out, runs))
        return results

    def test_hidden_ends(self):
        # A selected negative publishes root 2, or opposite exhaustion settles both.
        for meet in (False, True):
            for out, runs in self.paired(hidden_end(), 6, False, meet):
                self.assertEqual((out.optimum, out.last.live, out.last.pending), (12, 2, 1))
                self.assertEqual(out.gains("coin"), out.gains("queue"))
                for mode in ("degree", "closure", "hybrid"):
                    self.assertEqual(out.gains(mode), (2, 2))
                self.assertEqual(runs["closure", True].answers, (False, False))

    def test_retired_arrival(self):
        # R reaches root 2 *after* its own F verdict. The final state
        # therefore has only one missing root. A stale count forces F on B.
        for meet in (False, True):
            outcomes = self.paired(retired(), 3, True, meet)
            for out, runs in outcomes:
                self.assertEqual((out.optimum, out.last.missing, out.last.live), (6, 1, 1))
                self.assertEqual(out.last.queue_lead, "?")
                self.assertTrue(all(r.late_arrivals == 1 for r in runs.values()))
                self.assertEqual(out.gains("degree"), out.gains("coin"))
            second, records = outcomes[1]
            self.assertEqual(records["coin", True].cost, 2 * second.optimum)

    def test_pathwise_vs_stability(self):
        for meet in (False, True):
            (a, _), (b, _) = self.paired(unstable(), 2, True, meet)
            self.assertEqual((a.optimum, b.optimum), (4, 6))
            for out in (a, b):
                self.assertEqual((out.last.missing, out.last.live), (2, 1))
                self.assertEqual(out.gains("closure"), out.gains("coin"))
            for mode in ("degree", "queue", "hybrid"):
                self.assertEqual(a.gains(mode), (2, 2))
                self.assertEqual(b.gains(mode), (0, 0))

    def test_meeting_hurts_opposite_degree_rule(self):
        # R reaches 2 and meets the selected prefix. F could prove root 1
        # but only R settles both. The closure test avoids a measured loss.
        path = Batch(((1, 2), (2, 3), (3, 4)), (1, 2), 4)
        out, _ = verify(path, True, 1, 1)
        self.assertEqual((out.strict, out.optimum, out.last.live), (12, 8, 2))
        self.assertEqual(out.gains("degree"), (0, 0))
        self.assertEqual(out.gains("hybrid"), (2, 2))
        self.assertEqual(out.gains("closure"), (2, 2))

    def test_order_and_price_invariants(self):
        def rename(v):
            return (1 << 56) + 7 * v

        for graph in (*hidden_end(), *retired(), *unstable()):
            roots = graph.roots + graph.roots[::-1]
            copy = Batch(tuple((rename(x), rename(y)) for x, y in reversed(graph.arcs)),
                         tuple(map(rename, roots)), rename(graph.goal))
            for p, q in ((1, 1), (2, 1), (1, 4)):
                first, before = verify(graph, True, p, q)
                changed, after = verify(copy, True, 7 * p, 7 * q)
                self.assertEqual(first.ties, changed.ties)
                self.assertEqual(7 * first.optimum, changed.optimum)
                for script, outcome in before.items():
                    self.assertEqual(after[script].cost, 7 * outcome.cost)
                    self.assertEqual(after[script].answers, outcome.answers + outcome.answers[::-1])

    def test_invalid_permissions(self):
        for mode in ("peek", "DEGREE", None):
            self.assertNotIn(mode, MODES)
            with self.assertRaises(ValueError):
                run(retired()[0], True, 1, 1, True, mode)
        for args in [(1, 1, 1, True), (True, 0, 1, True), (True, 1, 1, 1)]:
            with self.assertRaises(ValueError):
                run(retired()[0], *args)
