"""Regression, consistency and premise checks for the product probe model."""
from collections import Counter
from fractions import Fraction
from math import comb
from random import Random
import unittest

from . import product_exhaust as exhaust
from . import product_probes as probes
from . import product_rdf, product_space as space, product_timeline, product_trial


class Certificates(unittest.TestCase):
    def test_signed_powers_and_cheapest_zero(self):
        catalog = {"x": (0,), "square": (0, 0), "xy": (0, 1), "y2": (1, 1),
                   "z": (2,), "xz": (0, 2), "zz": (2, 2), "zw": (2, 3)}
        values = exhaust.example(catalog, (2, 3, 0, 11))
        prices = dict(x=8, square=1, xy=3, y2=5, z=6, xz=0, zz=7, zw=0)
        chosen = probes.cheapest(catalog, values, prices)
        self.assertEqual(chosen.positive, ("square", "xy"))
        self.assertEqual(chosen.zeros, ("xz",))
        self.assertEqual(chosen.cost(prices), 4)
        paid = {"xy": 6, "square": 4, "xz": 0}
        self.assertEqual(probes.recover(catalog, paid), values)

    def test_contradictions_and_integer_scope(self):
        catalog = dict(x=(0,), y=(1,), xy=(0, 1), x2=(0, 0))
        for invalid in [dict(x=1, y=1, xy=0), dict(x=1, x2=2), dict(x2=2, xy=6)]:
            with self.assertRaises(ValueError):
                probes.recover(catalog, invalid)
        # Integer factors would both be 1, but that inference is outside the relaxation.
        with self.assertRaises(ValueError):
            probes.recover(catalog, {"xy": 1})
        with self.assertRaises(ValueError):
            probes.recover(dict(x=(0,), x_copy=(0,)), dict(x=2, x_copy=3))

    def test_small_exhaustive_oracles(self):
        receipt = exhaust.toy_cases()
        self.assertEqual(receipt["summary"]["full_assignments"], 1016)
        self.assertEqual(receipt["summary"]["subsets"], 17488)
        self.assertEqual(receipt["maximum_expected"], [5, 4])
        self.assertEqual(exhaust.hidden_leaf(6)["expected_each"], [4, 1])
        self.assertEqual(exhaust.complete(6, 3)["optimal"], 4)

    def test_random_powers_aliases_and_initial_answers(self):
        rng = Random(74317)
        for _ in range(200):
            catalog = {key: tuple(sorted(rng.choices(range(5), k=rng.randint(1, 5))))
                       for key in range(rng.randint(1, 10))}
            values = exhaust.example(catalog, [rng.randint(0, 4) for _ in range(5)])
            cert = probes.cheapest(catalog, values, dict.fromkeys(catalog, 1))
            priority = space.priorities(map(frozenset, catalog.values()))
            width = max(map(len, priority))
            paid = probes.run(catalog, values.__getitem__, priority=priority)
            self.assertEqual(probes.recover(catalog, paid), values)
            self.assertLessEqual(len(paid), comb(cert.size + width - 1, width) + cert.size - 1)
            self.assertTrue(all(priority[frozenset(catalog[k])] <= cert.size for k in catalog if values[k]))
            known = {k: v for k, v in values.items() if rng.randrange(4) == 0}
            extra = probes.run(catalog, values.__getitem__, initial=known, generator=rng)
            self.assertFalse(extra.keys() & known.keys())
            self.assertEqual(probes.recover(catalog, known | extra), values)

    def test_forced_queries_before_guessing(self):
        state = probes.State(dict(a=(0, 0), b=(0,), c=(0, 1), d=(1,)))
        state.observe("a", 0)
        self.assertEqual(state.choices(), ["d"])
        state.observe("d", 9)
        self.assertEqual(state.choices(), [])

    def test_degree_preserving_rdf_witnesses(self):
        roles, classes = Counter(), Counter()
        graphs = list(product_rdf.suites())
        for name, _, cases, meta in graphs:
            roles[(name.split("-")[0], meta["degrees"])] += 1
            classes.update(kind for _, kind, *_ in cases)
        self.assertEqual(sorted(roles.values()), [7, 10])
        self.assertEqual(classes, dict(control=153, direct=92, count=92, plus=92, inverse=92))
        cases = graphs[0][2]
        responses = [("timeout", None, None), ("ok", b"{}", 0)]
        result = product_trial.compare(cases, lambda: iter(responses))
        self.assertFalse(result["source_accepted"])
        self.assertEqual(result["status"], dict(timeout=1, invalid=1, unattempted=len(cases) - 2))

    def test_exact_separators(self):
        supports = list(map(frozenset, [(1,), (1, 2), (1, 2, 3)]))
        self.assertEqual(space.priorities(supports), dict(zip(supports, [2, 2, 1], strict=True)))
        m = space.Matrix()
        self.assertTrue(m.insert({1: 2, 2: 3}))
        self.assertTrue(m.insert({0: 3, 1: 5}))
        self.assertEqual(m.residual({0: 1}), {2: Fraction(5, 2)})

    def test_failed_attempt_is_always_charged(self):
        forms = dict(a={(1,): 1}, b={(2,): 1}, ab={(1, 2): 1}, alias={(1,): 1})

        def frame(k, n):
            return dict(key=k, rows=n, phase="test", metrics=dict(visits=0, searches=0),
                        status="timeout" if n is None else "count")

        attempts = [frame("ab", None), frame("a", 2), frame("b", 3), frame("ab", 6), frame("alias", None)]
        checks = dict(later={"alias": 2})
        result = product_timeline.replay(forms, {}, set(forms), {"b"}, attempts, checks)
        self.assertEqual((result["paid"], result["spared"]), (4, 1))
        self.assertEqual(result["failures_by_key"], dict(later=1))
        self.assertEqual(result["labels"]["derived/failure"], 1)
        attempts[-2] = frame("ab", 7)
        with self.assertRaises(ValueError):
            product_timeline.replay(forms, {}, set(forms), {"b"}, attempts, checks)


if __name__ == "__main__":
    unittest.main()
