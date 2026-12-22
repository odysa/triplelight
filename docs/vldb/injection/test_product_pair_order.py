"""Width-two finite sets, fixed-order closures, and price diagnostics."""
from fractions import Fraction
from itertools import combinations, permutations, product
from math import comb
from random import Random
import unittest

from . import product_exhaust as exact, product_pair_order as pairs, product_pair_check as check
from . import product_pair_ledger as ledger, product_probes as probes


class PairPolicy(unittest.TestCase):
    def test_scope_aliases_and_singletons(self):
        for bad in ({}, {"a": ()}, {"a": (0, 1, 2)}):
            with self.assertRaises(ValueError):
                pairs.initial(bad)
        catalog = dict(ab=(0, 1), aab=(0, 0, 1), ac=(0, 2), a=(0,), c=(2, 2))
        values = exact.example(catalog, [7, 5, 0])
        paid, draws = pairs.run(catalog, values.__getitem__, Random(1))
        self.assertEqual(draws, 0)
        self.assertEqual(list(paid)[0], "a")
        self.assertEqual(probes.recover(catalog, paid), values)
        self.assertEqual(len(paid), 3)

    def test_every_input_indispensability(self):
        labels = [t for n in (1, 2, 3) for t in combinations(range(3), n)] + [(0, 0, 1)]
        for mask in range(1, 1 << len(labels)):
            catalog = {i: row for i, row in enumerate(labels) if mask >> i & 1}
            need_all = all(probes.cheapest(catalog, exact.example(catalog, a),
                                           dict.fromkeys(catalog, 1)).size == len(catalog)
                           for a in product((0, 1), repeat=3))
            self.assertEqual(pairs.indispensable(catalog), need_all)
        self.assertTrue(pairs.indispensable(dict(a=(0, 3), b=(0, 4), c=(1, 2))))
        self.assertFalse(pairs.indispensable(dict(a=(0, 3), b=(0, 4), c=(3, 2))))

    def test_hidden_support_extra_witnesses(self):
        for n, width in [(4, 2), (4, 3), (5, 4)]:
            sets = [frozenset(x) for x in combinations(range(n), width)]
            for order in permutations(sets):
                observed = 0
                for i, hidden in enumerate(order):
                    observed += i + 1
                    observed += sum(not any(row <= hidden | {b} for row in order[:i])
                                    for b in set(range(n)) - hidden)
                self.assertEqual(Fraction(observed, len(order)), pairs.complete_mean(n, width))
        self.assertEqual(check.complete(5)["attained"], [13, 2])

    def test_rates_and_mixed_components(self):
        # Two disjoint positive components both touch the negative vertex 4.
        catalog = dict(enumerate([(0, 1), (2, 3), (0, 4), (1, 4), (2, 4), (3, 4), (4, 5)]))
        values = exact.example(catalog, [2, 7, 3, 11, 0, 0])
        costs = {i: (i + 2) ** 2 for i in catalog}
        methods, stats = ledger.policies(catalog, values, costs, {})
        self.assertEqual(stats["after_closure"], len(catalog))
        self.assertEqual(methods["unit_optimal"][0], 3)
        for name, by_label in [("label_ties", True), ("endpoint_ties", False)]:
            _, mean, _, _ = check.verify(catalog, values, by_label=by_label)
            self.assertEqual(methods[name][0], mean)
            self.assertGreater(methods[name][2], 1)
            for seed in range(25):
                paid, draws = pairs.run(catalog, values.__getitem__, Random(seed), by_label=by_label)
                self.assertEqual(probes.recover(catalog, paid), values)
                self.assertGreater(draws, 0)

    def test_conditioned_costs(self):
        forms = dict(a={(0,): 2}, b={(1,): 1}, ab={(0, 1): 1},
                     cd={(2, 3): 1}, abc={(0, 1, 2): 1})
        values = dict(a=6, b=2, ab=6, cd=0, abc=0)
        price = dict(a=4, b=6, ab=2, cd=2, abc=2)
        result = ledger.measure(forms, values, price, controls={"a"}, total=20)
        self.assertEqual(result["eligible"]["fixed"], 10)
        self.assertEqual(result["policies"]["price_optimal"]["total_price"], [14, 1])
        cheaper = ledger.measure(forms, values, price, prior=dict(b=2), controls={"a"}, total=20)
        self.assertEqual(cheaper["policies"]["endpoint_ties"]["requests"], [1, 1])
        with self.assertRaises(ValueError):
            ledger.measure(forms, values, price, prior=dict(b=1), controls={"a"}, total=20)

    def test_ratio_and_adversary(self):
        for c in range(1, 65):
            for n in {c, c * c, comb(c + 1, 2), 8 * c * c}:
                extra = pairs.bound(n, c) / c - 1
                self.assertLessEqual(8 * extra ** 2, n)
        result = check.star(7)
        self.assertLess(Fraction(*result["first_completion"]), 4)
        result = check.star(1024)
        self.assertEqual(result["uniform_classes"], [1025, 2])
        self.assertLess(Fraction(*result["first_completion"]), 4)


if __name__ == "__main__":
    unittest.main()
