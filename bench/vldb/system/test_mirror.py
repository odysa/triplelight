"""Controls on mirroring and admission across paired process halves."""

from itertools import product
import unittest

from mirror import same
from mirror_tables import margins, paired


class MirroredReports(unittest.TestCase):
    def test_geometric_direction(self):
        self.assertAlmostEqual(paired([4, 27], [1, 3]), 6)
        self.assertAlmostEqual(paired([1, 3], [4, 27], invert=True), 6)
        self.assertIsNone(paired([1, 1], None, invert=True))
        with self.assertRaises(ValueError):
            paired([5], [6])

    def test_linearly_separable_mechanisms(self):
        values = {
            k: 7 * 2 ** k[0] * 3 ** k[1] * 5 ** k[2] for k in product((0, 1), repeat=3)
        }
        for measured, expected in zip(margins(values), [2, 3, 5], strict=True):
            self.assertAlmostEqual(measured, expected)
        values[1, 0, 1] = None
        self.assertEqual(list(margins(values)), [None] * 3)
        del values[1, 0, 1]
        with self.assertRaises(ValueError):
            list(margins(values))

    def test_contrast_roundoff_does_not_cover_omitted_or_reordered_evidence(self):
        self.assertTrue(same([1.0], [1.0 + 1e-14]))
        self.assertFalse(same([1.0], [1.01]))
        self.assertFalse(same([1.0, 2.0], [2.0, 1.0]))
        self.assertFalse(same([1.0, 2.0], [1.0]))
        self.assertFalse(same({"calls": 1}, {"calls": True}))
        self.assertFalse(same({"q": "a"}, {"q": "b"}))
        self.assertFalse(same({"q": "a"}, {}))
