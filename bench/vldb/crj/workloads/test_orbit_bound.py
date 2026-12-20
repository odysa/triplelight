"""Independent arithmetic for predecessor-orbit certificates and their probe limit."""
import unittest


def discovery(tail, period):
    """First possible repeated checkpoint and the two walks to locate the tail."""
    if not period:
        return 2 * tail + 1
    if not tail:
        return 2 * period
    width = 1 << (max(tail + 1, period) - 1).bit_length()
    return 2 * (width - 1 + period) + period + 2 * tail


def two_tails(period):
    # Two disjoint one-step tails enter the same cycle. Every ID is
    # demanded once and the first overlap ID is one of the tails.
    m = period + 2
    pair = 2 * discovery(1, period)
    replay = 2 * (period + 1) - 1
    return dict(eager=pair + replay + m, deferred=pair + replay + 1, guard=16 * m)


class OrbitBound(unittest.TestCase):
    def test_deferred_degree_repair_matches_the_16m_envelope(self):
        for m in range(1, 257):
            highest = max(discovery(m - period, period) for period in range(m + 1))
            self.assertLessEqual(highest, 7 * m)
            self.assertLessEqual(2 * highest + 2 * m, 16 * m)

    def test_eager_probe_counterexample_and_asymptotic_tightness(self):
        self.assertEqual(two_tails(65), dict(eager=1100, deferred=1034, guard=1072))
        for bit in range(6, 32):
            period = (1 << bit) + 1
            result = two_tails(period)
            self.assertGreater(result["eager"], result["guard"])
            self.assertEqual(result["guard"] - result["deferred"], 38)
            before = two_tails(period - 1)
            self.assertLess(before["eager"], before["guard"])
