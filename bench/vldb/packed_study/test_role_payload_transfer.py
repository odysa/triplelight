"""Frozen transfer, before any new execution."""
import unittest

from role_payload_plan import Layout, PRIOR, capacity, digest, forecast, read
from role_payload_transfer import CONTROLS, TIGHT, remaining, select, transfer


class Transfer(unittest.TestCase):
    def test_sampling(self):
        keys = select()
        self.assertEqual(len(set(keys)), 24)
        self.assertEqual(sum(len(row) == 2 for row in keys), 8)
        self.assertEqual(keys[0], TIGHT)
        self.assertEqual(digest(remaining()), "b746e20c64078633684576bcd2e058324e065de755d7b1f2a470bdbde39b518b")
        self.assertEqual(digest(keys), "c458b88d75030affbeb8a005f4ed94a6334f2c12f9320e65eb83db9670a56667")
        self.assertEqual(digest(transfer()), "d9e5fcf3716403a4130a5c4e3e44795dcbcec687a1869acb0befa4e1d0698010")

    def test_dimension_sensitive_admission(self):
        layout = Layout(read(PRIOR)["setup"]["snapshot"])
        sides = [layout.prefixes[key] for key in TIGHT]
        for arm in CONTROLS[1:]:
            cold = forecast(layout, sides, arm, 0)
            self.assertEqual(cold["owner"], "pos")
            self.assertEqual(cold["wanted"], 97452)
            self.assertEqual(capacity(11, "pos") - cold["wanted"], 76)
            self.assertEqual(98304 - 852, cold["wanted"])
            self.assertLess(98304 - 853, cold["wanted"])


if __name__ == "__main__":
    unittest.main()
