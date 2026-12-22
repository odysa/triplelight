"""Independent parity checks for the rank-only empirical observer."""

from unittest import TestCase

from . import role_regret_profile as audit, role_safe_table as table
from .test_role_regret import incumbent


class ProbeCalls(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = table.generate()

    def test_full_suffix_hits_and_gaps(self):
        for n in (*range(3, 26), 65, 67, 128):
            all_keys = set(range(n))
            for m in range(3, n+1):
                first = n-m
                live = set(range(first, n))
                for y in range(2*m+1):
                    x = y+2*first
                    d = incumbent(n, all_keys, x)[2]
                    f = incumbent(n, live, x)[2]
                    clipped, safe = audit.quote(self.table, n, m, y, d, f)
                    self.assertLessEqual(clipped, d)
                    self.assertLessEqual(safe, min(d, f+2))

    def test_small_suffix_and_changed_price(self):
        for m in range(3):
            self.assertEqual(audit.quote(self.table, 0, m, 0, 3, m), (m, m))
        with self.assertRaisesRegex(ValueError, "finger bucket"):
            audit.quote(self.table, 3, 3, 1, 1, 2)
        with self.assertRaisesRegex(ValueError, "invalid old prefix"):
            audit.quote(self.table, 8, 4, 0, 1, 1)

    def test_profile_multiplicity(self):
        row = dict(wide=0, leaders=18, finger_comparisons=8, finger_probes=0,
                   dynamic_comparisons=8, dynamic_probes=0)
        work, _ = audit.quote_row(self.table, "0 0 0 0 0 10 3 3 1 1 1 8", row)
        self.assertEqual(work["table_bytes"], 56)
        self.assertEqual(work["calls"], 18)
        self.assertEqual(work["roots"], 8)
        with self.assertRaisesRegex(ValueError, "multiplicity"):
            audit.quote_row(self.table, "0 0 0 0 0 10 0 0 0 0 0 10", row)
