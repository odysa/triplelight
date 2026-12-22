"""Independent enumeration of choices, primary partitions and arbitrary reset patterns."""
from itertools import product
from random import Random
import unittest

from carry_cuts import Trace, regions
from reset_dual import Dual, Outside, components, separated, threshold
from sweep_budget import local
from test_carry_cuts import packed
from test_pos_sweep import profile
from test_wd_carry import keys


def brute(ordered, widths, donors, cap, dual, mask):
    value = None
    target = None
    for chosen in product(*[(0, 1) if d else (0,) for d in donors]):
        pairs = profile(ordered, widths, donors, chosen, cap)
        charges = [{d+dual.call*n for d, n in pair} for pair in pairs]
        worst = max(map(sum, product(*charges)))
        objective = dual.a*worst
        for w, d, bit in zip(widths, donors, chosen, strict=True):
            if bit:
                objective -= dual.b*(w-22)+dual.positive*int(d+dual.call > w-22)
        value = objective if value is None else min(value, objective)
        if bytes(chosen) == mask:
            target = objective
    return value, target


def check(test, counts, links, widths, donors, cap, dual):
    words = packed(counts, links, widths, donors)
    mask = bytearray(len(words))
    local(words, mask, dual.call)
    spans, _ = regions(words, cap)
    value, _ = components(words, spans, dual, mask, Trace(), cap)
    outside, seed = separated(Outside(words, spans), dual)
    best, target = brute(keys(counts, links), widths, donors, cap, dual, mask)
    test.assertEqual((value+outside, value+seed), (best, target))


class Minimax(unittest.TestCase):
    def test_physical_controls(self):
        from reset_worker import ROOT, controls
        import gzip
        import json
        expected = json.loads(gzip.decompress((ROOT/"reset-controls.json.gz").read_bytes()))
        actual = dict(controls())
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), 6)
        for name, row in actual.items():
            prices = row["priced"]
            if name == "synthetic-v5":
                self.assertEqual(prices["64"]["upper"], 80352)
                self.assertNotIn("conditioned", prices["256"])
            else:
                self.assertTrue(all(p["upper"] == 0 for p in prices.values()))

    def test_short_mixed(self):
        for counts, links, widths in product(product((1, 2), repeat=3), product((0, 1), repeat=2),
                                              product((36, 61), repeat=3)):
            for dual in (Dual(7, 9, 2), Dual(3, 5, 7), Dual(4, 1, 0, 15)):
                check(self, counts, links, widths, [27, 32, 50], 128, dual)

    def test_variable_geometries(self):
        rng = Random(181252)
        for _ in range(600):
            n = rng.randint(2, 7)
            counts = [rng.choice((1, 1, 2, 3)) for _ in range(n)]
            links = [rng.choice((0, 1, 1, 1)) for _ in range(n-1)]
            widths = [rng.randint(27, 100) for _ in counts]
            donors = [rng.choice((0, 27, 50, 65, 115)) for _ in counts]
            call = rng.choice((0, 2, 7, 64, 256))
            dual = (Dual(call, 1, 0, rng.randint(1, 200)) if rng.randint(0, 1) else
                    Dual(call, rng.randint(0, 91), rng.randint(1, 101)))
            check(self, counts, links, widths, donors, 200, dual)

    def test_adjoining_active_keys(self):
        widths = [50, 60, 50, 60, 50, 60, 50]
        for dual in (Dual(11, 4, 3), Dual(1, 3, 2), Dual(12, 1, 0, 9)):
            check(self, [1, 1, 2, 1, 2, 1, 1], [1]*6, widths,
                  [30, 27, 60, 29, 36, 80, 0], 150, dual)

    def test_price_tangent(self):
        samples = (([38, 64, 52], [27, 32, 56]), ([62, 72, 66], [27, 28, 41]))
        for widths, donors in samples:
            words = packed([1, 2, 3], [1, 1], widths, donors)
            for call in (0, 7, 256):
                gain, reserve = local(words, bytearray(3), call)
                dual, upper = threshold(words, call, gain, reserve)
                separated_dual, _ = separated(words, dual)
                self.assertEqual(-separated_dual//dual.b, upper)


if __name__ == "__main__":
    unittest.main()
