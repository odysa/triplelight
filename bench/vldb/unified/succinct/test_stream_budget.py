import unittest

from stream_budget import check, size


class StreamLimits(unittest.TestCase):
    def test_whole_relation(self):
        plan = check(1_253_567_798, 92_498_623, 8604)
        self.assertEqual(plan["status"], "eligible")
        self.assertEqual(plan["max_owner_slots"], 694_966_284)
        self.assertEqual(plan["sweep_bytes"], 10_301_337_460)
        self.assertEqual(plan["build_bytes"][0], 19_179_741_644)
        self.assertEqual(plan["image_bytes"], 14_430_974_168)
        self.assertGreater(plan["query_headroom"], 800_000_000)

    def test_tight_and_refused_grants(self):
        dims = (1_253_567_798, 92_498_623, 8604)
        exact = size(*dims)["sweep_mib"]
        self.assertEqual(check(*dims, sweep_mib=exact)["status"], "eligible")
        self.assertEqual(check(*dims, sweep_mib=exact-1)["status"], "insufficient-sweep-grant")
        self.assertEqual(check(*dims, build_mib=16384)["status"], "insufficient-builder-grant")
        self.assertEqual(check(*dims, address_gib=22)["status"], "address-space-exceeded")
        self.assertEqual(check(100_000_000, *dims[1:], sweep_mib=1792)["status"], "eligible")

    def test_unknown_sp_fits_and_reserved_fields_reject_oversize(self):
        for n, s, p in [(617, 129, 3), (719, 417, 198), (239, 1, 1), (99, 33, 32)]:
            ceiling = size(n, s, p)
            for m in range(max(p, s), n+1):
                smaller = size(n, s, p, m)
                for key, count in smaller["order_slots"].items():
                    self.assertLessEqual(count, ceiling["order_slots"][key])
        for dims in [(1, 0, 1), (1, 1, 2), (100_000, 20, 32769), ((1 << 31)+1, 1, 1)]:
            with self.assertRaises(ValueError):
                size(*dims)
