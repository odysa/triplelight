"""Bind every reported control to the compact archive. The CLI independently regenerates it."""
from collections import Counter
import json
import unittest

from alignment_study import occurrences
from credit import curve
from credit_replay import FILE, summary
from credit_study import Counts, FILE as ALIGNMENT, HISTORY, PRIOR, PROTOCOL, SHA256, read
from history_study import POLICIES
from prepare import digest


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = read(FILE)
        cls.rows = cls.archive["rows"]

    def test_anchors_and_report(self):
        self.assertEqual(digest(FILE.read_bytes()),
                         "8229bcae2dab9c2f1ceb79a861568f1e8dd803eed440d617feed81b05ac0b21d")
        self.assertEqual((self.archive["alignment"], self.archive["history"], self.archive["protocol"]),
                         (SHA256, PRIOR, PROTOCOL))
        self.assertEqual((digest(ALIGNMENT.read_bytes()), digest(HISTORY.read_bytes())), (SHA256, PRIOR))
        report = summary(self.archive)
        self.assertEqual(digest((json.dumps(report, sort_keys=True, indent=2) + "\n").encode()),
                         "0e3f0003af48e288db41ebeaf49888a7c1b7080c126a3197f3eabc171f891ec7")
        self.assertEqual(report["all_U"]["reserve_violations"], 2933)
        self.assertEqual(report["all_brackets"]["fits_excluded"], 550)

    def test_no_hidden_extra_call_refunds(self):
        prices = {tuple(k): (Counts(*u[:6]), Counts(*e[:6]))
                  for k, u, e in read(ALIGNMENT)["rows"]}
        profile = Counter()
        for (tag, gate), n in occurrences(read(HISTORY)).items():
            u, e = prices[tag]
            self.assertEqual(u.total, e.total)
            profile[curve(u)[0], curve(e)[0]] += n
        self.assertEqual(profile, {(0, 0): 29590, (2, 0): 2465, (2, 2): 22789, (3, 2): 26})

    def test_joint_limits_and_exposure(self):
        failures = []
        plain = Counter()
        for tag, (saved, copied, budget, base), u, e in self.rows:
            limit = POLICIES[tag[3]].ceiling
            for endpoint, row in (("U", u), ("E", e)):
                opt = row["optimal"]["work"]
                small = row["minimum_peak"]["work"]
                self.assertEqual(opt[:2], small[:2])
                self.assertLessEqual(small[2], base + 40)
                self.assertLessEqual(small[2], limit + 32)
                plain[endpoint, "optimal"] += opt[2] > limit
                plain[endpoint, "minimum"] += small[2] > limit
                if tag[2] and budget and saved > copied and small[2] > limit:
                    failures.append((tag, endpoint, base, small[2], row["under_peak"]))
        self.assertEqual(plain, {("U", "optimal"): 556, ("E", "optimal"): 555,
                                 ("U", "minimum"): 550, ("E", "minimum"): 550})
        self.assertEqual(failures, [(["corpus", 64, 1, j], endpoint, 16362, 16394, [8, 1])
                                    for j in range(84, 88) for endpoint in ("U", "E")])

    def test_common_schedules(self):
        pairs = Counter(tuple(tag[1:]) for tag, (s, c, b, _), u, e in self.rows
                        if tag[2] and b and s > c)
        for axis in (2, 3):
            scalar = Counter()
            for row in self.rows:
                key = tuple(row[0][1:])
                if pairs[key] != 2:
                    continue
                selected = row[axis]
                route = selected["greedy"][1]
                self.assertFalse(route["violations"])
                self.assertEqual(route["work"][:2], selected["optimal"]["work"][:2])
                self.assertEqual(route["work"][2], row[1][3])
                scalar[key] += selected["room"] == 0
            self.assertEqual(sum(v == 2 for v in scalar.values()), 37)
