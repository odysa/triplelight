"""Check phase accounting against explicit byte counts and malformed census data."""

import unittest

from sizing import growth, limits


class Capacity(unittest.TestCase):
    def test_exact_filling_and_growth(self):
        self.assertEqual(
            [growth(i) for i in range(10)], [0, 4, 4, 4, 4, 8, 8, 8, 8, 16]
        )
        self.assertEqual(
            [growth(i, 5) for i in range(5, 12)], [5, 10, 10, 10, 10, 10, 20]
        )

    def sample(self, n):
        return dict(
            rows=n,
            subjects=n,
            tokens=n,
            heads=n,
            provisional=n,
            span=1,
            labels=n,
            predicates=1,
            cap=65536,
            extensions=0,
            patches=0,
            s_range=n - 1,
            p_range=0,
            o_range=n - 1,
        )

    def test_last_window_and_repeated_source_rows(self):
        for n in (1, 2048, 2049, 65536, 65537, 10000000):
            x = self.sample(n)
            x["source"] = 2 * n
            a = limits(x)
            self.assertEqual(a["input_bytes"], 48 * n)
            self.assertEqual(a["scratch_bytes"], 24 * n)
            remaining = n
            reads = 0
            width = a["per_run_window"] // 24
            while remaining:
                block = min(x["cap"], remaining)
                remaining -= block
                reads += len(range(0, block, width))
            self.assertEqual(reads, a["merge_refills"])

    def test_invalid_census(self):
        x = self.sample(42)
        for change in (
            dict(labels=43),
            dict(heads=44),
            dict(extensions=1),
            dict(subjects=0),
            dict(patches=1),
        ):
            with self.assertRaises(ValueError):
                limits(x | change)


if __name__ == "__main__":
    unittest.main()
