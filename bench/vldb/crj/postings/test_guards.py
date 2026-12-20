"""Propagation needs physical support and must preserve nonempty returns."""
import unittest

from ..oracle.graph import Cursor, Graph, LimitExceeded
from .guard_checks import positive_cover, reduce_cover, reduced
from .guards import exact


def until(cursor, goal):
    while not cursor.done and not cursor.seen(goal):
        cursor.step()
    return cursor.length


class GuardProofs(unittest.TestCase):
    def test_combining_guards_and_the_second_pending_branch(self):
        # h1 reaches {a,p1}, h2 reaches {b,p2}. Only their union
        # covers both members of the third root's frontier {a,b}.
        edges = [(0, 3), (0, 4), (1, 3), (1, 5), (2, 4), (2, 6)]
        edges += [(v, t) for t in range(7, 10) for v in range(10, 20)]
        rows = [(1, 7), (2, 8), (0, 9)]
        for inverse in (True, False):
            query = [(t, s) for s, t in rows] if inverse else rows
            for guard, expected in (("none", 15), ("sole", 14), ("one", 14), ("union", 13)):
                plan = exact(Graph(range(20), edges), query, True, inverse, guard=guard)
                self.assertEqual(plan.cost, expected)
        # An uncovered second branch can lead to the requested target.
        graph = Graph(range(20), edges + [(4, 9)])
        plan = exact(graph, rows, True, False)
        self.assertTrue(plan.lengths["f", 0] >= 5 or plan.lengths["r", 9] >= 2)

    def test_no_circular_free_guards_and_nonempty_cycle(self):
        edges = [(0, 1), (1, 0)] + [(w, v) for v in (2, 3) for w in range(4, 10)]
        graph = Graph(range(10), edges)
        plan = exact(graph, [(0, 2), (1, 3)], True, False)
        self.assertEqual((plan.relaxation, plan.cost, plan.direct), (0, 4, 8))
        graph = Graph([0, 1], [(0, 1), (1, 0)])
        rows = [(0, 0), (1, 0)]
        for relay, cost in (("none", 3), ("head", 3), ("arrival", 2)):
            self.assertEqual(exact(graph, rows, True, False, relay=relay).cost, cost)
        self.assertEqual(exact(graph, [(0, 0)], False, False).cost, 0)
        self.assertEqual(exact(Graph([0], []), [(0, 0)], True, False).cost, 1)

    def test_private_chain_and_reverse_eol_distraction(self):
        case = reduce_cover(2, [{0, 1}], 1)
        self.assertTrue(all(v in case.graph.nodes for p in case.demands for v in p))
        (h, z), *replicas = case.demands
        reverse = Cursor(z, case.graph.reverse)
        self.assertIsNone(reverse.step())
        self.assertTrue(reverse.done)
        front = Cursor(h, case.graph.forward)
        while not front.done:
            front.step()
        self.assertEqual(front.length, 2*case.size+3*2+10)
        self.assertEqual(front.length + 2*len(replicas), case.bound)
        for s, t in replicas:
            source = Cursor(s, case.graph.forward)
            source.step()
            source.step()
            self.assertEqual(len(source.pending), 1)
            self.assertTrue(set(source.pending) <= front.arrived)
            self.assertNotIn(t, front.arrived)
        # Taking the first reverse EOL unconditionally would abandon h.
        self.assertTrue(reduced(2, [{0, 1}], 1)["within"])

    def test_shortcuts_are_not_recursively_promoted(self):
        case = reduce_cover(2, [{0}, {1}], 1)
        physical = exact(case.graph, case.demands, True, False)
        self.assertEqual((case.bound, physical.cost), (97, 104))
        # If a shortcut could itself issue a new guard, complete both
        # optional helpers backwards, exhaust the first replica, then
        # visit the second element just once to inherit the common tail.
        paid = 2
        covered = set()
        for s, t in case.demands[2:]:
            root = Cursor(s, case.graph.forward)
            while not set(root.pending) <= covered:
                root.step()
            self.assertNotIn(t, covered | root.arrived)
            paid += root.length
            covered.update(root.arrived)
            covered.add(s)
        self.assertEqual(paid, 87)

    def test_positive_heads_available_before_their_use(self):
        family = [{0, 1}, {1, 2}, {0, 2}]
        case = positive_cover(3, family, 2)
        helpers, (z, p), starts = case.demands[:3], case.demands[3], case.demands[4:]
        paid, supporters = 0, {}
        for h, goal in helpers[:2]:
            cursor = supporters[h] = Cursor(h, case.graph.forward)
            paid += until(cursor, goal)
            self.assertEqual(cursor.length, 2*case.size+6)
        reverse = Cursor(p, case.graph.reverse)
        paid += until(reverse, z)
        self.assertEqual(reverse.length, 2*case.size+6)
        self.assertTrue(all(h in reverse.arrived for h, _ in helpers))
        for s, target in starts:
            current = Cursor(s, case.graph.forward)
            while current.pending[0] not in supporters:
                current.step()
            self.assertIn(target, supporters[current.pending[0]].arrived)
            paid += current.length
        self.assertLessEqual(paid, case.bound)
        for relay in ("head", "arrival"):
            self.assertTrue(reduced(3, family, 2, positive=True, relay=relay)["within"])
            self.assertFalse(reduced(3, family, 1, positive=True, relay=relay, meeting=True)["within"])

    def test_incomplete_search_stops_explicitly(self):
        graph = Graph([0, 1], [(0, 1)])
        for cap in ("events", "work", "states"):
            with self.assertRaises(LimitExceeded):
                exact(graph, [(0, 1)], True, False, **{cap: 0})
        for rules in (dict(guard="inferred"), dict(relay="transitive"), dict(states=-1)):
            with self.assertRaises(ValueError):
                exact(graph, [(0, 1)], True, False, **rules)
        self.assertEqual(exact(Graph([0], [], False), [(0, 1)], True, True).cost, 0)
