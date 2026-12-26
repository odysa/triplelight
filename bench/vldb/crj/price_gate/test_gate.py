"""Small finite adversaries and public receipts only. No WDBench execution."""

from fractions import Fraction as F
from itertools import combinations, product
import unittest

from ..oracle.graph import Cursor, Graph, offline
from .__main__ import archive
from .bounds import bounds, optimistic
from .lottery import allocate, price, ratio, solve


def exhaustive(points):
    """Independent primal check. Enumerate vertices and segment/diagonal intersections."""
    e, u = map(min, zip(*points, strict=True))
    normalized = [(F(x, e), F(y, u)) for x, y in points]
    pure = min(map(max, normalized))
    best = pure
    for (x, y), (a, b) in combinations(normalized, 2):
        if (x - y) * (a - b) < 0:
            t = (b - a) / (x - y + b - a)
            best = min(best, t * x + (1 - t) * a)
    return pure, best


def graph_case():
    # Three independent negative demands. Two different private incoming
    # leaves per target, one shared forward hub with two children.
    edges = [(s, 4) for s in (1, 2, 3)] + [(4, 5), (4, 6)] + [(i, 7 + (i - 10) // 2) for i in range(10, 16)]
    graph = Graph(range(1, 16), edges)
    pairs = [(1, 7), (2, 8), (3, 9)]
    streams = {}
    for role, roots, adj in zip("fr", zip(*pairs), graph.orient(False), strict=True):
        for root in roots:
            cursor, previous = Cursor(root, adj), None
            keys = streams[role, root] = []
            while not cursor.done:
                keys.append((role, cursor.pending[0], previous))
                previous = cursor.step()
    return pairs, streams, offline(graph, pairs, True, False)


def charge(streams, lengths):
    cells = {x for key, n in lengths.items() for x in streams[key][:n]}
    return sum(lengths.values()), len(cells)


class Gate(unittest.TestCase):
    def test_realizable_unsupported_pure_optimum(self):
        pairs, streams, batch = graph_case()
        self.assertFalse(any(batch.decisions.values()))
        # There is no witness except an exhaustion. Removing all but one
        # exhaustion per pair can only reduce both charges.
        points = set()
        for sides in product("fr", repeat=len(pairs)):
            chosen = [(side, s if side == "f" else t) for side, (s, t) in zip(sides, pairs, strict=True)]
            points.add(charge(streams, {k: len(streams[k]) for k in chosen}))
        self.assertEqual(points, {(15, 15), (17, 17), (19, 14), (21, 11)})
        self.assertEqual(exhaustive(points), (F(14, 11), F(25, 21)))
        self.assertEqual(min(points, key=lambda x: ratio(x, (15, 11))), (19, 14))
        # At the line crossing 2E+3U=75, (19,14) costs 80. To each
        # side it loses to an endpoint with a more favorable slope.
        for constraints in (batch.one_sided, batch.meeting):
            result, lengths = allocate(streams, constraints)
            self.assertEqual(result["ratio"], F(25, 21))
            self.assertEqual(result["dual"], (3, 2, 75))
            self.assertEqual(result["lottery"], ((F(11, 21), (15, 15)), (F(10, 21), (21, 11))))
            for plan, (_, point) in zip(lengths, result["lottery"], strict=True):
                self.assertEqual(charge(streams, plan), point)
                for (s, t), cert in constraints.items():
                    self.assertTrue(cert.decided(plan["f", s], plan["r", t]))

    def test_scalar_and_dual_certificates(self):
        points = [(e, u) for e in range(1, 4) for u in range(1, e + 1)]
        families = [[p for i, p in enumerate(points) if mask >> i & 1] for mask in range(1, 1 << len(points))]
        families += [[(6, 6), (7, 4), (9, 3)], [(8, 7), (9, 5), (11, 4)]]
        for family in families:
            def oracle(a, b):
                return min(family, key=lambda x: price(x, a, b))

            e, u = map(min, zip(*family, strict=True))
            expected_pure, expected_mix = exhaustive(family)
            solution = solve(oracle)
            self.assertEqual(solution["ratio"], expected_mix)
            a, b, paid = solution["dual"]
            self.assertTrue(all(a * y + b * x >= paid for x, y in family))
            self.assertEqual(F(paid, a * u + b * e), expected_mix)
            self.assertLessEqual(len(solution["lottery"]), 2)

            quotes = {p: min(x + p * y for x, y in family) for p in (0, 1, 3)}
            gate = bounds(quotes, u, 3)
            fixed, mixed = gate["deterministic"], gate["randomized"]
            self.assertLessEqual(fixed["lower"], expected_pure)
            self.assertLessEqual(expected_pure, fixed["upper"])
            self.assertLessEqual(mixed["lower"], expected_mix)
            self.assertLessEqual(expected_mix, mixed["upper"])

            # Reconstruct abstract families attaining the outer bounds.
            groups = gate["supports"].values()
            w = mixed["adverse_cell_weight"]
            pure_table = [max(g, key=lambda z: ratio(z, (e, u))) for g in groups]
            mixed_table = [max(g, key=lambda z: (1 - w) * F(z[0], e) + w * F(z[1], u)) for g in groups]
            lower_table = optimistic(quotes, u)
            for table in (lower_table, pure_table, mixed_table):
                self.assertTrue(all(y <= x <= 3 * y for x, y in table))
                self.assertEqual(min(y for _, y in table), u)
                for p, fee in quotes.items():
                    self.assertEqual(min(x + p * y for x, y in table), fee)
            self.assertEqual(exhaustive(lower_table), (fixed["lower"], mixed["lower"]))
            self.assertEqual(exhaustive(pure_table)[0], fixed["upper"])
            self.assertEqual(exhaustive(mixed_table)[1], mixed["upper"])

    def test_inconsistent_or_free_quotes(self):
        self.assertIsNone(bounds({0: 0, 1: 0}, 0, 0)["randomized"])
        self.assertIsNone(solve(lambda *_: (0, 0))["ratio"])
        # Concavity alone permits secants 3/2 on both sides of price
        # two, but no integral cell count realizes that support.
        for quotes, u, r in (({0: 0, 1: 1}, 0, 3), ({0: 3, 2: 6, 4: 9}, 1, 5), ({0: 4}, 1, 3)):
            with self.assertRaises(ValueError):
                bounds(quotes, u, r)

    def test_registered_large_request(self):
        report = archive("c2rpqs/143")
        self.assertFalse(report["allocations_recovered"])
        for arm, cell, event, expected in (
            ("paired", 55956, 459363, F(8192850683, 6636226495)),
            ("meeting", 55918, 458129, F(4098171001, 3316672651)),
        ):
            data = report["policies"][arm]
            self.assertEqual(data["price_pair"], ("4", "16"))
            self.assertEqual(data["pair_lottery_upper"], expected)
            self.assertEqual(data["randomized"]["upper"], expected)
            self.assertEqual(data["strictly_better_on_both"], ["1", "4"])
            self.assertEqual(data["supports"]["4"][0][0], event)
            self.assertEqual(data["supports"]["4"][1][1], cell)
            self.assertEqual(data["deterministic"]["use_price"], "16")
            for x, y in data["recorded_controls"].values():
                self.assertLess(event, x)
                self.assertLess(cell, y)
