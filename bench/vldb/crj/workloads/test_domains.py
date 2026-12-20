import unittest

from domains import fixture


class EndpointDomains(unittest.TestCase):
    def test_one_formal_demand_per_witness(self):
        for family in ("multi", "inverse", "empty"):
            case = fixture(family, 129)[2]
            self.assertEqual(case["demands"], 129 * 5 * 4**2)
            self.assertLessEqual(case["pairs"], 13**2)
        self.assertEqual(fixture("empty", 129)[2]["typed"][0], 0)
        self.assertGreaterEqual(fixture("star", 129)[2]["typed"][0], 129)

    def test_guard_selects_before_any_pair_request(self):
        self.assertEqual(fixture("guard", 16)[2]["demands"], 3 * 12)
        self.assertEqual(fixture("both", 16)[2]["demands"], 3 * 12 - 8)
        for family, width in (("overflow", 129), ("boundary", 128)):
            self.assertEqual(fixture(family, 129)[2]["width"], width)
