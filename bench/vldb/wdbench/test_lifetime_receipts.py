"""Replay both complete lifetime schedules and retain all failed resource objectives."""
from hashlib import sha256
import json
import unittest

from lifetime_check import inverse
from lifetime_replay import FILE, chronology, optimize, read, replay


class Schedules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(FILE)
        cls.report = replay(cls.data)
        cls.points = {name: {r["ceiling"]: r for r in summary["points"]}
                      for name, summary in cls.report["schedules"].items()}

    def test_frozen_schedule(self):
        self.assertEqual(sha256(FILE.read_bytes()).hexdigest(),
                         "5d68b89df824c57eb8956ed1840aa72813e15bc558063fa054d6ee5e6d057934")
        raw = json.dumps(self.report, sort_keys=True, indent=2)+"\n"
        self.assertEqual(sha256(raw.encode()).hexdigest(),
                         "1b01b62b524feebecd826cfb9444a273ed7a0b30b09256613865612dcf411ded")
        self.assertEqual((self.report["tables"], self.report["alternatives"]), (102, 71667))
        self.assertEqual([self.report["schedules"][k]["fragments"] for k in ("corpus", "reverse")],
                         [69906, 69926])

    def test_explicit_refusals_and_nonmonotonicity(self):
        for schedule in self.points.values():
            for level, entry in schedule.items():
                scores = entry["results"]
                self.assertEqual(scores["actual"]["strict"] is None, level == 0)
                self.assertEqual(scores["prepaid"]["neutral"] is None, level >= 24576)
            self.assertIsNone(schedule[234717]["results"]["epoch"]["strict"])
            a, b = (schedule[n]["results"]["epoch"]["strict"]["bytes_saved"]
                    for n in (65536, 131072))
            self.assertGreater(a, b)

    def test_body_and_reversal(self):
        for order, lower, upper in (("corpus", 1250085, 1253532), ("reverse", 1285724, 1294466)):
            panel = self.points[order][131072]["results"]
            choice = panel["actual"]["strict"]
            self.assertEqual(choice["calls"], 219)
            self.assertEqual(choice["bytes_saved"], lower)
            self.assertEqual(panel["outer"]["strict"]["bytes_saved"], upper)
        corpus = self.points["corpus"]
        self.assertEqual(corpus[32768]["results"]["actual"]["strict"]["bytes_saved"], 590454)
        timeline = corpus[131072]["actual"]["strict"]
        self.assertEqual([item[2] for item in timeline], [-1, -1, -4, 7, 1, -3])
        self.assertEqual(max(item[-1] for item in timeline), 110051)

    def test_endpoint_recovery_and_overlap_rejection(self):
        self.assertEqual(inverse([0, 5, 12, 17], (0, 3), 5), [(0, 1), (2, 3)])
        self.assertEqual(inverse([0, 5, 12, 17], (0, 3), 7), [])
        with self.assertRaises(ValueError):
            chronology({(0, 1), (1, 2), (2, 4)})
        alternatives = [(0, 1, [(0, 9, 3)]), (1, 2, [(-1, 10, 4)])]
        scores, paths = optimize(alternatives, 12, 12)
        self.assertEqual(scores["strict"]["bytes_saved"], 10)
        self.assertEqual(len(paths["neutral"]), 1)
