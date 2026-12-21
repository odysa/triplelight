import unittest

from packed_search import METHODS, analyze, operations


def trace(method, comparisons):
    return {"directory." + method: 1, "directory.words": 8, "directory.comparisons": comparisons,
            "frames.target": 16, "frames.visits": 4, "filter.carry": 1}


class Search(unittest.TestCase):
    def test_only_completed_matched_activations(self):
        arms = [{"ok": ("ok", trace(m, n)), "idle": ("ok", {}), "capped": ("oversized_bytes", {}),
                 "changed": ("ok", {**trace(m, n), "frames.visits": i})}
                for i, (m, n) in enumerate(zip(METHODS, (30, 31, 20)))]
        result = analyze(arms)
        self.assertEqual(list(result["by_query"]), ["ok"])
        self.assertEqual(result["totals"]["resume_more"], 1)
        self.assertEqual(result["totals"]["gallop_fewer"], 1)
        self.assertEqual(result["incomplete"], {"capped": ("oversized_bytes",) * 3})
        self.assertEqual(result["changed_dispatch"], ["changed"])

    def test_wrong_method_counts_and_bounds(self):
        for row in (trace("restart", 25), trace("gallop", 100), trace("gallop", 4),
                    {"filter.carry": 1}, {"directory.gallop": 1}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                operations(row, "gallop")
