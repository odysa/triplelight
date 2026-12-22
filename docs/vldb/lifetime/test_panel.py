"""Several unrelated proof certificates can share an eventual direction and root."""

from itertools import product
from unittest import TestCase

from bench.vldb.crj.oracle.graph import Graph
from .. import role_native, role_prefixes
from . import panel


class Delivery(TestCase):
    def test_two_by_many(self):
        for n in (2, 3, 4, 5, 8, 16, 64, 128):
            pairs = list(product(range(2), range(2, n+2)))
            graph = Graph(range(n+2), pairs)
            extra = [(x, 1, x) for x in range(n+2)]
            model = role_prefixes.Projection(graph, pairs, literal=True, other_predicates=extra)
            self.assertEqual((len(model.certs), sum(model.answers.values())), (2*n, 2*n))
            observed = role_native.predict("Meeting", model.certs)
            self.assertEqual(observed["events"], [2*n, 2*n])
            rows, costs = panel.snapshots(model.certs, observed, True)
            measured = panel.price(rows, costs, 2)
            self.assertEqual(measured["row_order"], n)
            self.assertEqual(measured["optimum"], 2)
            self.assertEqual(sum(w for w, _ in costs.values()), 2*n)

    def test_reject_tampered_replay(self):
        model = role_prefixes.Projection(Graph([0, 1], [(0, 1)]), [(0, 1)])
        observed = role_native.predict("Meeting", model.certs)
        observed["events"][0] += 1
        with self.assertRaisesRegex(ValueError, "measured totals"):
            panel.snapshots(model.certs, observed)
