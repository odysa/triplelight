"""Hand-computable clock examples, malformed exports and publication checks."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pairing import ARMS, LEADS, PAIRS, contributions, estimate, read_cell


class Estimates(unittest.TestCase):
    @staticmethod
    def example(first, second):
        x = [dict(zip(("0", "1"), row)) for row in [first, second] * 4]
        y = [{"0": 80, "1": 20} for _ in x]
        return estimate(x, y, ["0"], [True, False] * 4)

    def test_focus_flip(self):
        z = self.example((100, 10), (100, 10))
        self.assertAlmostEqual(z["gm"], 1.1)
        self.assertAlmostEqual(z["share"], .8)
        self.assertEqual(z["fewer"], [("0", .5), ("1", 1.25)])
        self.assertEqual(z["flips"], 1)
        self.assertEqual(z["worst"], ("0", 160))
        self.assertEqual(z["worst_call"], (20, "0", 0))
        self.assertEqual(z["slower_calls"], 8)
        self.assertAlmostEqual(z["points"][0], 20)
        self.assertAlmostEqual(z["points"][1], -10)

    def test_block_weight_and_mirror(self):
        # Alternating half and 1.8 times stock. Pooled sums give 1.15.
        z = self.example((30, 20), (160, 20))
        self.assertAlmostEqual(z["gm"], .9**.5)
        self.assertEqual(z["ties"], 8)
        self.assertFalse(z["stable"])
        self.assertAlmostEqual(z["max_split"], 1.8)
        self.assertEqual(z["flips"], 0)

    def test_strict_boundary(self):
        self.assertTrue(self.example((77, 20), (77, 20))["stable"])
        self.assertFalse(self.example((78, 20), (78, 20))["stable"])

    def test_zero_net_shift(self):
        self.assertEqual(contributions([100] * 8, [100] * 8, [60] * 8, [50] * 8), (10, -10))
        focus, rest = contributions([50, 200] * 4, [100] * 8, [40, 160] * 4, [80] * 8)
        self.assertAlmostEqual(focus, 0)
        self.assertAlmostEqual(rest, 0)


class Integrity(unittest.TestCase):
    label = ("mini", "cold", "embedded", "fresh")

    def rows(self, fault=None):
        for pair, (a, b) in enumerate(PAIRS):
            for k, lead in enumerate(LEADS):
                for i in range(36):
                    q = 35 - i if k % 2 else i
                    # Constant times per arm make every reuse exact.
                    x = 100 + ord(a)
                    y = 100 + ord(b)
                    if (pair, k, i) == (1, 0, 0) and fault == "reuse":
                        x += 1
                    if k == 1 and fault == "mirror":
                        q = i
                    if i == 2 and fault == "duplicate":
                        q = 1
                    delta = x - y + (fault == "delta")
                    fields = [*self.label, ARMS[a], ARMS[b], k, lead, i, q, x, y, delta]
                    yield "\t".join(map(str, fields)) + "\n"

    def test_pair_alignment(self):
        self.assertEqual(len(read_cell(self.rows(), self.label, {})), 8)
        for mutation in ["reuse", "mirror", "duplicate", "delta"]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                read_cell(self.rows(mutation), self.label, {})

    def test_figure(self):
        tree = ElementTree.parse(HERE / "screen.svg")
        self.assertEqual(tree.getroot().get("role"), "img")
        self.assertTrue(tree.findtext("{*}title"))
        self.assertTrue(tree.findtext("{*}desc"))
        self.assertEqual(len(tree.findall(".//{*}circle")), 17)
        self.assertFalse(tree.findall(".//{*}script"))
        self.assertFalse(tree.findall(".//{*}image"))


if __name__ == "__main__":
    unittest.main()
