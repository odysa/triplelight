import unittest
from supports import fixture


class SupportCases(unittest.TestCase):
    def test_shapes(self):
        counts = {"apart": 8, "common": 192, "stagger": 192, "inverse": 192, "missing": 8,
                  "repeat": 192, "guard": 72, "star": 200, "return": 216}
        for family, expected in counts.items():
            with self.subTest(family=family):
                self.assertEqual(fixture(family, 8)[-1]["typed"][0], expected)

    def test_boundaries(self):
        for n in [1, 63, 64, 65, 129]:
            self.assertEqual(fixture("repeat", n)[-1]["typed"][0], n*24)
        with self.assertRaises(ValueError):
            fixture("unsupported", 4)
