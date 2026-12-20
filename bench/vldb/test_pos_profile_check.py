"""Independent profile ordering and incomplete replay checks."""

import struct
import unittest

if __package__:
    from .pos_pareto import Action, RATES
    from .pos_profile_check import crc32c, expected_crc, summarize
else:
    from pos_pareto import Action, RATES
    from pos_profile_check import crc32c, expected_crc, summarize


class ProfileTests(unittest.TestCase):
    def test_ties_keep_earlier_actions_and_source_cost(self):
        menu = [Action("inline", 100, 0, 0), Action("whole", 40, 120, 1),
                Action("prefix", 50, 80, 1), Action("suffix", 50, 80, 1),
                Action("slice", 45, 90, 2), Action("merged", 45, 140, 1)]
        # At rate 1,000, whole breaks even with inline. Prefix, suffix and
        # slice share a price. Fewer source bytes, then first position win.
        wire = struct.pack("<QQ3BI13x", 20000, 0, 0, 254, 254, 288)
        self.assertEqual(expected_crc(288, menu, 1000), crc32c(wire))

    def test_complete_curve_requires_every_rate_and_correct_profile(self):
        menu = [Action("inline", 30, 0, 0)]
        samples = {("sample", "all"): {22: menu}}
        times = {f"{method}_{i}": t for i in "abcd" for method, t in (("full", 100), ("measure", 50))}
        data = [dict(suite="sample", codec="all", block=22, rate=r, profile_crc32c=expected_crc(22, menu, r),
                     **times) for r in (*RATES, 2**32 - 1)]
        self.assertTrue(all(row[-2:] == (-50, 4) for row in summarize(samples, data)))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            list(summarize(samples, data[:-1]))
        data[-1]["profile_crc32c"] ^= 1
        with self.assertRaisesRegex(ValueError, "wrong gains"):
            list(summarize(samples, data))
