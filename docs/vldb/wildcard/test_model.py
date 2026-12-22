"""Independent bag interpreter and adverse information tests for OPTIONAL wildcard probes."""

from itertools import product
from math import prod
import unittest

from . import model, packet
from .oracle import A, B, C, K, M, P, Q, R, W, X, Y, Z, document, examples, matches


class Semantics(unittest.TestCase):
    def test_freshness_and_scope(self):
        direct = [(X, K, C)]
        edge, step = (X, P, Y), (Y, Q, Z)
        for arms in [
            [edge], [edge, (W, Q, Z)], [edge, step, (Y, R, M)],
            [edge, step, (Z, R, W), (W, P, M)], [edge, (Y, Q, X)],
            [edge, (Y, Q, Y)], [edge, (Y, W, Z)], [(Y, P, X), step],
            [(M, P, Y), step]
        ]:
            self.assertIsNone(model.recognize(document(direct, arms)), arms)
        text = document(direct, [edge, step])
        nested = text.replace(b" } OPTIONAL { ", b" OPTIONAL { ")[:-2] + b" } }"
        self.assertIsNone(model.recognize(nested))
        with self.assertRaises(ValueError):
            matches(nested, set())
        with self.assertRaises(ValueError):
            matches(document(direct, [edge, (Y, W, Z)]), set())
        for required in [direct + [(M, Q, B)], [(X, K, X)], direct + [(X, Q, M), (X, P, M)]]:
            self.assertIsNone(model.recognize(document(required, [edge, step])))

    def test_all_two_key_relations(self):
        possible = list(product([A, B], [P, Q], [A, B]))
        for _, text in examples():
            source = model.recognize(text)
            self.assertIsNotNone(source)
            for bits in range(256):
                graph = {(A, K, C), (B, K, C)}
                graph.update(t for i, t in enumerate(possible) if bits & (1 << i))
                if bits % 2:
                    graph.update([(A, R, A), (A, R, B)])
                observed = [len(matches(q, graph)) for q in source.probes()]
                totals = [[len(matches(t, graph)) for t in step] for step in source.totals()]
                oracle = len(matches(text, graph))
                answer = model.interval(observed, totals)
                self.assertLessEqual(answer["lower"], oracle)
                self.assertLessEqual(oracle, answer["upper"])

    def test_later_absence_reactivates_a_global_scan(self):
        text = dict(examples())["long"]
        data = {(A, K, C), (A, P, B), (B, K, C), (B, R, C), (A, R, A), (C, R, B)}
        self.assertEqual(len(matches(text, data)), 6)
        self.assertEqual(model.interval([2, 1], [[0, 3]])["lower"], 6)

    def test_invalid_or_partial_probes_are_refused(self):
        for values in [[], [0], [2, 3], [1, 1, 1, 0], [True, 1], [0, 0, 0]]:
            with self.assertRaises(ValueError):
                model.masses(values)
        for tails in [[], [[]], [[True]], [[1, 1, 1]], [[2], [3]]]:
            with self.assertRaises(ValueError):
                model.interval([1, 0], tails)
        probes = packet.assemble([("only", model.recognize(dict(examples())["ordinary"]))],
                                 [(b"control", 7)], {})
        for rows in [[3, 2, 9], [3, 2, 9, 6], [3, 4, 9, 7], [3, 2, 9, 7, 1]]:
            with self.assertRaises(ValueError):
                probes.checked(rows)
        self.assertEqual(probes.checked([3, 2, 9, 7])["only"]["lower"], 11)


def sums(cells):
    return [sum(c for k, c in enumerate(cells) if k & i == i) for i in range(len(cells))]


class Information(unittest.TestCase):
    def test_every_coordinate_can_matter_after_all_others_are_known(self):
        for degree in product(range(2, 5), repeat=3):
            costs = [[n] for n in degree]
            initial = sums([2] * 8)
            floor = model.interval(initial, costs)["lower"]
            for missing in range(8):
                values = initial.copy()
                values[missing] += 1
                cells = model.masses(values)
                self.assertEqual(sums(cells), values)
                self.assertTrue(set(cells) <= {1, 2, 3})
                diff = prod(1 - n if missing & (1 << i) else n for i, n in enumerate(degree))
                self.assertEqual(model.interval(values, costs)["lower"], floor + diff)

    def test_unit_totals_remove_dependencies_and_products_remain_exact(self):
        empty = model.interval([5, 3, 2, 1], [[1], [0]])
        self.assertEqual(empty["upper"], empty["lower"])
        mass = 1 << 110
        large = model.interval([mass, 0, 0, 0], [[1 << 48], [1 << 52]])
        self.assertEqual(large["lower"], 1 << 210)
        self.assertEqual(large["lower"], large["upper"])

    def test_same_subject_probes_can_attain_both_endpoints(self):
        def token(i):
            return f"<https://example.org/t{i}>".encode()

        def variable(i):
            return f"?x{i + 10}".encode()

        for m in (1, 2, 3):
            direct, arms = [(X, K, C)], []
            cells = [(k + 2) % 3 for k in range(1 << m)]
            totals = [i + 2 for i in range(m)]
            for i in range(m):
                y, z = variable(2 * i), variable(2 * i + 1)
                arms.extend([(X, token(i), y), (y, token(m + i), z)])
            text = document(direct, arms)
            source = model.recognize(text)
            for endpoint, owner in [("lower", A), ("upper", B)]:
                graph = set()
                for k, count in enumerate(cells):
                    for j in range(count):
                        root = token(100 + 10 * k + j)
                        graph.add((root, K, C))
                        graph.update((root, token(i), B) for i in range(m) if k & (1 << i))
                for i, total in enumerate(totals):
                    graph.update((owner, token(m + i), token(20 + j)) for j in range(total))
                values = [len(matches(q, graph)) for q in source.probes()]
                tails = [[len(matches(q, graph)) for q in suffix] for suffix in source.totals()]
                self.assertEqual(values, sums(cells))
                self.assertEqual(tails, [[n] for n in totals])
                self.assertEqual(model.interval(values, tails)[endpoint], len(matches(text, graph)))
