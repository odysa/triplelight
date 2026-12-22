"""Check the complete archived source experiment and retain negative controls."""
from hashlib import sha256
from pathlib import Path
import unittest

from source_context import compare
from source_release import digest, read, replay


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-source"


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = replay(ROOT)
        cls.physical = cls.report["physical"]

    def test_worker_and_archive(self):
        for name, seal in (
            ("physical", "271e037175f1c883d6248cd9966798ad601e7915a1b830ca0a2f43def0e8eb65"),
            ("processing", "a1245523b18a531a2fff3d07bfe580e64bc518d1f5ac0b6f70af139ca3c72b4a"),
        ):
            path = ROOT / f"{name}.json.gz"
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), seal)
            self.assertEqual(read(path)["setup"]["worker"], dict(
                revision="cc19b1b354ba29105f9a46a71d1807f586dd301d",
                sha256="a715594b4078066eeabe552979a008756970ac581e7e72c71b0d1a8b8a72b5eb"))
        self.assertEqual(digest(self.report), "15ac685fab81c583ece410510f5bd70bedad9a4c34a995f4432b4c62b0c5b976")

    def test_complete_execution(self):
        self.assertEqual(self.report["failures"], [])
        self.assertEqual(self.physical["samples"], 1152)
        self.assertEqual(self.physical["prior_checks"], 384)
        self.assertEqual(self.physical["prior_errors"], [])
        self.assertEqual(self.physical["prediction_errors"], [])
        timed = self.report["processing"]
        self.assertEqual((timed["samples"], timed["paired"]), (34560, 34560))
        self.assertEqual(timed["route_errors"], [])
        self.assertEqual({r["n"] for r in timed["call_ns"].values()}, {576})
        self.assertEqual({r["n"] for r in timed["child_cpu_us"].values()}, {24})
        costs = self.report["paired"]
        for key, n in (("call_ns", 34560), ("summed_ns", 576), ("child_cpu_us", 576)):
            records = costs[key].values()
            self.assertEqual(sum(r["n"] for r in records), n)
            for delta in records:
                self.assertEqual(delta["n"], delta["lower"] + delta["equal"] + delta["higher"])

    def test_active_roles(self):
        totals = self.physical["totals"]
        signatures = self.physical["signatures"]
        for cache in (11, 64):
            for panel, runs, saved, hits, added, occupancy, excluded in (
                ("same", 3, 13887, 9, 2088, 8352, 0),
                ("cross", 10, 17384, 12, 8096, 28336, 2),
            ):
                group = f"{cache}-{panel}"
                off = totals[group+"-off"]
                self.assertEqual(totals[group+"-commit"], totals[group+"-spare"])
                for option in ("spare", "commit"):
                    label = f"{group}-{option}"
                    row = totals[label]
                    owner = signatures[label]
                    self.assertEqual(off["bytes"] - row["bytes"], saved)
                    self.assertEqual(off["reads"] - row["reads"], hits)
                    self.assertEqual((row["added"], row["source"], row["reclaimed"]), (added, occupancy, 0))
                    self.assertEqual(off["paid"], row["paid"])
                    self.assertEqual(row["high"] - off["high"], occupancy)
                    self.assertEqual(owner["replay"], hits)
                    if option == "commit":
                        self.assertEqual(owner["excluded"], excluded)
                    delta = self.report["sequence_cost"][f"{group}-bytes-{option}-off"]
                    self.assertEqual((delta["lower"], delta["higher"], delta["equal"]), (runs, 0, 24-runs))

    def test_cursor_regressions(self):
        earlier = compare(ROOT)
        self.assertEqual(digest(earlier), "5e9dd26c8b3e8f0f06dbbeb99880d23b72c2ab677858fbe976ff73f07ff1eda7")
        for cache, panel, larger in (
            (11, "same", 12), (11, "cross", 11), (64, "same", 13), (64, "cross", 14)
        ):
            costs = earlier["history"][f"{cache}-{panel}-commit"]["vs_cursor"]
            self.assertEqual(costs["higher"], larger)
            self.assertLess(costs["total"], 0)

        for role, faster, slower in (("capture", 181, 538), ("replay", 975, 33), ("refused", 786, 985)):
            paired = earlier["cohorts"][f"four-{role}-commit-off"]
            self.assertEqual((paired["lower"], paired["higher"]), (faster, slower))
