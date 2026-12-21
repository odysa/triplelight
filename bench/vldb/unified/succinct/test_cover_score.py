"""Confirm the analytical counts against an explicit classifier on every ordered pair."""

from itertools import product
from pathlib import Path
import unittest

from cover_score import K, LANES, package, evaluate
from reverse_panel import inspect, ENVELOPE


class Counts(unittest.TestCase):
    def test_ordered_pairs(self):
        for salt in range(5):
            members = [((3 << s) | (1 << (s + 247)) | (1 << (13 + salt)) |
                        (1 << (81 + salt * s))) for s in range(7)]
            members[6] = members[5]
            codes = [0, 0, 0, 1, 2, 3, 3]
            groups = package(members, codes)
            for mode in ("off", "shared", "all"):
                summary = evaluate(groups, mode)
                possible = certain = actual = tests = 0
                for s, t in product(range(len(members)), repeat=2):
                    pair = (codes[s], codes[t])
                    use = (mode == "all" or
                           mode == "shared" and all(not groups[c][1] for c in pair))

                    def verdict(index, j):
                        n, _, counts, bins = groups[codes[index]]
                        if not use:
                            return "check" if bins[j // (K // LANES)] else "no"
                        if counts[j] == n:
                            return "yes"
                        return "check" if counts[j] else "no"

                    for j in range(K):
                        left, right = verdict(s, j), verdict(t, j)
                        if "no" in (left, right):
                            continue
                        possible += 1
                        certain += left == right == "yes"
                        tests += left == "check"
                        if members[s] >> j & 1:
                            tests += right == "check"
                            actual += members[t] >> j & 1
                self.assertEqual(actual, sum((a & b).bit_count() for a, b in product(members, repeat=2)))
                self.assertEqual(summary[-4:], (possible, certain, actual, tests))

    def test_reject_extra_rotations(self):
        root = Path(__file__).resolve().parent / "results/frontier/a17-unbalanced"
        for name in ("ontology", "citations"):
            for label, probes, cycles in (("smoke", 32, 1), ("full", 512, 2)):
                with self.assertRaises(ValueError):
                    inspect(root / label / f"{name}.csv", probes, cycles, ENVELOPE)


if __name__ == "__main__":
    unittest.main()
