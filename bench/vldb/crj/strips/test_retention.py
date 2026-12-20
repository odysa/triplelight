"""Pin the complete fixed-order retention comparison over finite staircases."""
import unittest

from .retention import verify


class Retention(unittest.TestCase):
    def test_all_ordered_boundary_promotions_preserve_the_two_prefix_orders(self):
        self.assertEqual(verify(), dict(local_transitions=2_000, matrices=160_000, schedules=1_440_000,
                                       adjacent_policy_pairs=1_920_000, strict_pairs=306_189,
                                       terminal_beats_restart=5_313, carry_beats_terminal=88_470,
                                       violations=0))
