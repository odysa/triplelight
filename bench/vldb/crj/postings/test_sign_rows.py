"""Check the proof boundary of closure-aware offers and the implicit contact tests."""
from itertools import product
import unittest

from ..oracle.graph import Graph, LimitExceeded
from .sign_row_checks import both_growing, check, retired, retired_case
from .sign_rows import _Boundary, solve
from .signs import MODELS
from .spokes import Seed


def windows():
    for v in range(3):
        others = [i for i in range(3) if i != v]
        for mask, ended in product(range(4), (False, True)):
            first = [x for i, x in enumerate(others) if mask >> i & 1]
            seed = Seed(v, {v: first})
            for _ in range(len(first)+ended):
                seed.advance(2)
            can_grow = not ended and len(first) < 2
            missing = {x for x in others if can_grow and (not first or x > first[-1])}
            yield seed, {v, *first}, missing


class StrongOffers(unittest.TestCase):
    def test_sorted_boundary_against_all_explicit_suffixes(self):
        for (f, left, more_x), (r, right, more_y) in product(windows(), repeat=2):
            outside = [(x, y) for x, y in product(range(3), repeat=2)
                       if x != y and not (x in left and y in right)]
            for bits in range(1 << len(outside)):
                req = _Boundary(outside, bits).requirements(f, r, 2)
                rows = {p for i, p in enumerate(outside) if bits >> i & 1}
                a = not rows.isdisjoint(product(more_x, right))
                b = not rows.isdisjoint(product(left, more_y))
                both = not (a or b) and not rows.isdisjoint(product(more_x, more_y))
                self.assertEqual(req, (a, b, both))

    def test_joint_future_and_last_slot(self):
        case = both_growing()
        self.assertEqual(case["cover"], dict(events=40, max_roles=4, joint_constraints=1, joint_slots=1))
        self.assertEqual(case["all_windows"]["max_roles"], 5)

    def test_false_sign_can_require_a_previously_retired_slot(self):
        center = retired_case(4, 8, True)
        self.assertEqual(center["online"], 1120)
        self.assertEqual(center["prices"]["coupled"][1], 200)
        self.assertEqual(center["repaired"]["events"], 396)
        self.assertEqual(center["repaired"]["max_roles"], 3)
        self.assertEqual(center["all_windows"]["max_roles"], 7)
        self.assertGreater(center["full_rounds"], center["prices"]["coupled"][1])
        self.assertEqual(set(center["guards"].values()), {1120})

    def test_real_return_and_identity(self):
        graph = Graph(range(2), [(0, 1), (1, 0)])
        for plus in (False, True):
            check(graph, [(0, 0), (1, 1), (0, 0)], plus, True, 1)
        absent = Graph(range(2), [], predicate_known=False)
        for mode in MODELS:
            c, _, result = solve(absent, [(0, 0), (2, 2), (0, 1)], False, False, 1, mode, 4, 1)
            self.assertEqual(c["events"], 0)
            self.assertEqual(result, {(0, 0): True, (2, 2): False, (0, 1): False})
        g, requests, _, _ = retired(1, 1)
        with self.assertRaises(LimitExceeded):
            solve(g, requests, True, False, 1, "coupled", 0, 1, limit=2)
