"""Offline checks for paired reporting, including comparisons spanning two reports."""
import copy
import unittest

import mode_summary as summary


class Paired(unittest.TestCase):
    def setUp(self):
        self.hashes = {"q": "a" * 64}
        self.start = dict(timed_ms=[3, 1, 2], warmup_ms=[5, 4], median_ms=2)
        other = dict(timed_ms=[6, 5, 4], warmup_ms=[2, 7], median_ms=5)
        row = {"answer": [0, "b" * 64], "http": {"A": [self.start, other], "B": [other, other]}}
        self.a = dict(kernel="Linux", boot="one", cache_mib=512, stats=True, query_sha256=self.hashes,
                      binaries={k: {"triplelight": k.lower() * 64} for k in "AB"},
                      manifest_sha256="c" * 64, queries={"q": row})
        self.b = copy.deepcopy(self.a)
        self.b["binaries"] = {k: self.a["binaries"][v] for k, v in zip("AB", "BA")}

    def test_means_of_medians_without_cross_boot_timing(self):
        ref = dict(self.a, boot="other")
        result = summary.chain([self.a, self.b], self.hashes, ref)
        self.assertEqual(result[0]["q"]["http"], [3.5, 5])
        self.assertIn("3.500 → 5.000", list(summary.table(result[0], self.a))[-1])
        for changed in [dict(self.b, boot="different"), dict(self.b, stats=False), self.a,
                        dict(self.b, manifest_sha256="f" * 64), dict(self.b, query_sha256={})]:
            with self.assertRaises(ValueError):
                summary.chain([self.a, changed], self.hashes)

    def test_reject_mismatch_truncation_and_stale_medians(self):
        self.b["queries"]["q"]["answer"][0] = 1
        with self.assertRaises(ValueError):
            summary.chain([self.a], self.hashes, self.b)
        self.start["median_ms"] = 1
        with self.assertRaises(ValueError):
            summary.chain([self.a], self.hashes)
        self.start["median_ms"] = 2
        self.a["queries"]["q"]["http"]["A"].pop()
        with self.assertRaises(ValueError):
            summary.chain([self.a], self.hashes)


if __name__ == "__main__":
    unittest.main()
