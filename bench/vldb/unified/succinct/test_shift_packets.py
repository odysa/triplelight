import unittest

from shift_packets import DOSES, pairs


class Exchanges(unittest.TestCase):
    def test_collisions_are_skipped_and_every_edit_is_reversible(self):
        keys = [0, 1, 2, 3, 4, 0, 2, 2, 1, 0]
        for dose in range(4):
            edits = pairs(keys, dose)
            before, after = [], []
            for i, key in enumerate(keys):
                row = list(range(4*key, 4*key+4))
                before.extend(row)
                if i in edits:
                    lane, x = edits[i]
                    row[lane] = x
                    self.assertEqual(len(set(row)), 4)
                after.extend(row)
            self.assertEqual(sorted(before), sorted(after))
            self.assertEqual(len(edits), 2*dose)
        self.assertNotIn(0, edits)
        self.assertNotIn(2, edits)

    def test_last_positive_and_first_negative_price(self):
        self.assertTrue({2875, 2876} <= set(DOSES))
        self.assertEqual(92056-8*(4+4*2875), 24)
        self.assertEqual(92056-8*(4+4*2876), -8)
