import unittest
from bridges import fixture, NAMES


class Bridges(unittest.TestCase):
    def test_all_closed_forms(self):
        for name in NAMES:
            expected = {"disjoint": 2, "identity": 2, "absent": 0, "reject": 0}.get(name, 24)
            with self.subTest(name=name):
                self.assertEqual(fixture(name, 4)[2]["typed"][0], expected * 4)

    def test_hidden_repeats_span_batches(self):
        for n in [1, 63, 64, 65, 129]:
            self.assertEqual(fixture("repeated", n)[2]["typed"][0], 24 * n)
