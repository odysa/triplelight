"""Run with python3 -IB test_tier_analysis.py TABLES -v after the official audit."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tier_analysis as tier

DIRECTORY = None
OUTPUT = "a6cdeffc6ac8637b9b0528515912fb907e2b2eb1a696b1669ae86f3648c28d66"


def event(ns, status="ok", verdict="completed"):
    return dict(ns=str(ns), status=status, verdict=verdict)


class Rules(unittest.TestCase):
    def test_strict_boundaries(self):
        control = event(100_000)
        for ns, expected in ((150_000, "within"), (150_001, "over"),
                             (200_000, "over"), (200_001, "large")):
            self.assertEqual(tier.classify(control, event(ns)), expected)

    def test_partial_windows(self):
        control = event(1)
        rows = [(control, r) for r in (event(2), event(0), event("", "timeout", "blocked"),
                                       event(42, "timeout"), event(1, verdict="wrong"))]
        states = [tier.classify(*p) for p in rows]
        self.assertEqual(states, ["over", "unresolved"] + ["unavailable"] * 3)
        stats = tier.aggregate(rows, states)
        self.assertEqual((stats["planned"], stats["resolved"], stats["resolved_over_1_5"]), (5, 1, 1))
        for key in ("speedup", "control_sum_ns", "arm_p99_ns"):
            self.assertIsNone(stats[key])

    def test_individual_nearest_rank(self):
        pairs = [(event(i), event(202 - 2*i)) for i in range(1, 101)]
        stats = tier.aggregate(pairs, [tier.classify(*p) for p in pairs])
        self.assertEqual((stats["control_p99_ns"], stats["arm_p99_ns"]), (99, 198))
        self.assertEqual(stats["speedup"], 0.5)


class Registration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if DIRECTORY is None:
            raise unittest.SkipTest("pass the official tier tables to verify the registration")
        cls.views = tier.analyze(DIRECTORY)

    def test_all_views(self):
        pins = [sha256(tier.render(self.views[key])).digest() for key in sorted(self.views)]
        self.assertEqual(sha256(b"".join(pins)).hexdigest(), OUTPUT)

    def test_all_denominators(self):
        rows = self.views["coverage"]
        self.assertEqual(len(rows), 60)
        self.assertEqual(sum(r["planned"] for r in rows), 22_650)
        self.assertEqual(sum(r["timeout"] for r in rows), 8)
        self.assertEqual(sum(r["blocked"] for r in rows), 1_276)
        for trial, label, completed in (("0", "27", 27), ("1", "57", 0)):
            failed = [r for r in rows if r["trial"] == trial and r["timeout"]]
            self.assertEqual(len(failed), 4)
            for r in failed:
                self.assertEqual((r["timeout_labels"], r["completed"]), (label, completed))

    def test_repeated_labels(self):
        targets = [r for r in self.views["frequency"] if r["packet"] == "target"]
        self.assertEqual([r["over"] for r in targets], [2468, 2373, 2368, 2405])
        for row in self.views["frequency"]:
            histogram = [row[f"labels_over_{i}"] for i in range(5)]
            self.assertEqual(4*(sum(histogram) + row["incomplete_labels"]), row["planned"])
            self.assertEqual(sum(i*n for i, n in enumerate(histogram)), row["over"])
            if row["packet"] == "scans":
                self.assertEqual((row["unavailable"], row["resolved"]), (232, 0))

    def test_images_and_order(self):
        starts = [dict(r, input_rows="100000000", build_status="ok") for r in self.views["builds"]]
        tier.validate_images(starts)
        with self.assertRaisesRegex(ValueError, "arm order"):
            tier.validate_images(starts[::-1])
        for r in starts:
            if r["arm"] == "D-tier-meet":
                r["image_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "different intersection images"):
            tier.validate_images(starts)

    def test_directory_path(self):
        for r in self.views["probes"]:
            self.assertEqual((r["direct"], r["direct_hits"], r["added_hits"], r["lost_hits"]),
                             (170, 20, 0, 0))
            if r["arm"] == "D-tier-meet":
                self.assertEqual((r["probed"], r["join_lookups"], r["one_hit"], r["two_hits"]),
                                 (34, 38, 4, 0))
        self.assertEqual({r["degree"] for r in self.views["misses"]}, {"1992", "3661", "5160", "12138"})
        self.assertTrue(all(r["over_and_100us"] == 8 for r in self.views["misses"]))


if __name__ == "__main__":
    DIRECTORY = Path(sys.argv.pop(1))
    unittest.main()
