"""Challenge the aggregate checks and the arithmetic pair-exclusion argument."""

from copy import deepcopy
from fractions import Fraction as Q
from math import gcd, lcm
from pathlib import Path
from random import Random
import json
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from audit_price import decode_work, verify
from support import bracket, impossible_pair
from game import robust


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = map(json.loads, (HERE / "evidence.jsonl").read_bytes().splitlines())
        cls.source = next(r for r in rows if (r["id"], r["model"]) == ("c2rpqs/143", "paired"))

    def test_tight_support(self):
        floors, _, values = decode_work(self.source)
        self.assertEqual(tuple(floors[k] for k in [1, 2, 16096]), (36790, 46650, 398750))
        self.assertEqual(values[((1, 3172), (2, 1289), (16096, 770))], 578427888)
        self.assertEqual(bracket(self.source["concave"], floors), (3, 3, 48386723))
        self.assertEqual(verify(self.source, scalar=True), Q(4431870747, 3711750670))
        self.assertEqual(verify(self.source, scalar=False), Q(289213944, 241933615))

    def test_challenges(self):
        for field, replacement in [
            (("cuts", 0, "steps", -1, "pending"), 1),
            (("cuts", 0, "steps", -1, "lower"), 1),
            (("cuts", 1, "weights", 0, 1), 2),
            (("cuts", 0, "plan"), "not a hash"),
            (("cuts", 0, "curve", 0, 1), -1),
            (("concave", "support", 0, 1), "0"),
            (("concave", "support", 1, 1), "1"),
            (("concave", "dual", 0, 1), 0),
            (("concave", "value"), "1"),
            (("probes",), 1),
        ]:
            with self.subTest(field=field):
                record = deepcopy(self.source)
                container = record
                for key in field[:-1]:
                    container = container[key]
                container[field[-1]] = replacement
                with self.assertRaises(ValueError):
                    verify(record, scalar=False)
        record = deepcopy(self.source)
        record["cuts"] = [c for c in record["cuts"] if c["weights"] != [[2, 1]]]
        with self.assertRaises(ValueError):
            verify(record, scalar=False)

    def test_pair_filter_never_excludes_known_segments(self):
        # Every pair is on a positive price plane. Use nonprimitive differences,
        # varying common denominators, a zero coordinate step, and sign changes.
        rng = Random(143)
        tested = 0
        for _ in range(600):
            a, b, c = [rng.randrange(1, 6) for _ in range(3)]
            i, j = [rng.randrange(-5, 6) for _ in range(2)]
            if i == j == 0:
                continue
            d = (i * c, j * c, -a * i - b * j)
            widths = [abs(v) + rng.randrange(4) for v in d]
            denominator = rng.choice([211, 229, 257])
            numerator = rng.randrange(1, denominator)
            p = [Q(2 * max(widths)) + Q(numerator * v, denominator) for v in d]
            q = lcm(*(x.denominator for x in p))
            numerators = [int(x * q) for x in p]
            self.assertGreater(q, 2 * max(widths))
            self.assertTrue(any(gcd(k, q) == 1 for k in numerators))
            self.assertFalse(impossible_pair(numerators, q, widths, [a, b, c]))
            tested += 1
        self.assertGreater(tested, 550)

    def test_budget_is_a_failure(self):
        curves = [((1, 9), (2, 5)), ((1, 12), (3, 3))]

        def choose(weights):
            return min(curves, key=lambda h: sum(w * n * min(m, k) for k, w in weights for m, n in h))

        self.assertEqual(robust(choose, 3, all_caps=False)["value"], "1")
        self.assertEqual(robust(choose, 3, all_caps=True)["value"], "57/55")
        with self.assertRaisesRegex(RuntimeError, "oracle budget"):
            robust(choose, 3, all_caps=True, limit=2)


if __name__ == "__main__":
    unittest.main()
