"""Make incomplete comparisons fail closed while keeping every result visible."""
from copy import deepcopy
import hashlib
import unittest

import compare


class Comparison(unittest.TestCase):
    def setUp(self):
        self.queries = [("one", "a"), ("again", "a"), ("empty", "b"), ("two", "c")]
        hashes = {name: hashlib.sha256(q.encode()).hexdigest() for name, q in self.queries}
        self.proof = dict(input_sha256="1" * 64, manifest_sha256="2" * 64, boot="boot", dataset="test")
        self.info = dict(self.proof, queries_sha256=hashes, cache_args=[], clear_before_each_request=True)
        self.ref = dict(self.proof, query_sha256=hashes, queries={}, stats=True, cache_mib=6144)
        self.peer = {}
        for name, q in self.queries:
            answer = [0 if q == "b" else 1, q * 64]
            sample = dict(warmup_ms=[8, 5], timed_ms=[6, 1, 4, 3, 2], median_ms=3)
            self.peer[name] = dict(deepcopy(sample), cache_entries_after_clear=[0] * 7,
                                   rows_sha256=answer.copy())
            row = dict(answer=answer)
            for mode in ["http", "owned", "ids"]:
                row[mode] = {t: [deepcopy(sample), deepcopy(sample)] for t in "AB"}
            self.ref["queries"][name] = row

    def result(self):
        return compare.compare(self.ref, self.queries, self.proof, self.info, self.peer, "http", "B")

    def test_duplicates_and_empties_stay_in_totals(self):
        self.ref["queries"]["one"]["http"]["B"][0].update(timed_ms=[1] * 5, median_ms=1)
        report = self.result()
        self.assertEqual(report["all_requests"]["triplelight_ms"], 11)
        self.assertEqual(report["all_requests"]["peer_ms"], 12)
        self.assertEqual(report["all_requests"]["ties"], 3)
        self.assertEqual(report["distinct_nonempty"]["requests"], 2)
        self.assertEqual(report["queries"]["again"]["duplicate_of"], "one")

    def test_no_ratio_for_failed_or_incorrect_query(self):
        self.peer["one"] = {"error": "timed out"}
        self.peer["two"]["rows_sha256"][1] = "0" * 64
        report = self.result()
        self.assertEqual(report["queries"]["one"]["status"], "error")
        self.assertEqual(report["queries"]["two"]["status"], "mismatch")
        self.assertNotIn("peer_ms", report["queries"]["two"])
        self.assertEqual(report["all_requests"], dict(requests=4, matched=2))

    def test_no_cross_boot_or_different_input(self):
        for field in ["dataset", "boot", "input_sha256", "queries_sha256"]:
            with self.subTest(field=field):
                before = self.info[field]
                self.info[field] = "incorrect"
                with self.assertRaises(ValueError):
                    self.result()
                self.info[field] = before
        self.proof["manifest_sha256"] = "d" * 64
        with self.assertRaises(ValueError):
            self.result()

    def test_all_modes_and_both_starts_are_required(self):
        self.ref["queries"]["empty"]["ids"]["A"].pop()
        with self.assertRaises(ValueError):
            self.result()

    def test_missing_question(self):
        del self.peer["empty"]
        with self.assertRaises(ValueError):
            self.result()

    def test_cache_and_samples(self):
        for field, replacement in [("timed_ms", [1] * 4), ("median_ms", 5), ("warmup_ms", [2]),
                                   ("timed_ms", [1, 2, 3, 4, float("inf")]),
                                   ("cache_entries_after_clear", [0] * 6 + [1])]:
            with self.subTest(field=field):
                sample = self.peer["two"]
                before = sample[field]
                sample[field] = replacement
                with self.assertRaises(ValueError):
                    self.result()
                sample[field] = before


if __name__ == "__main__":
    unittest.main()
