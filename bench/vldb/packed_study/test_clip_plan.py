"""Pre-measurement checks of coverage authority, assignments and unchanged prior control."""
from collections import Counter
import unittest

from clip_collect import REGISTER
from clip_physical import work
from clip_plan import ARMS, fixed, pairs
from clip_release import check, summary
from overlap_release import accounting
from role_checks import records
from role_release import digest


class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.forecasts = fixed()

    def test_seal(self):
        self.assertEqual(digest(self.plan), REGISTER)
        self.assertEqual(digest(self.forecasts), "870c570e9254feb087b3e2c3cc559b423609592c3ed41d8cce61f8ae632f0d4b")
        self.assertEqual(len({tuple(j) for j in self.plan["jobs"]}), 1280)
        self.assertEqual(len(self.plan["oracle"]), 47)
        self.assertEqual(len(self.forecasts), 768)

    def test_disjoint_cases_and_balanced_orders(self):
        same = {tuple(p["a"]) for p in self.plan["cases"]["same"]}
        crossover = self.plan["cases"]["cross"]
        self.assertEqual(Counter(p["kind"] for p in crossover),
                         Counter(apart=6, equal=6, crossing=6, nested=6))
        for a, b in zip(crossover[::2], crossover[1::2], strict=True):
            self.assertEqual((a["a"], a["b"], a["spans"]), (b["b"], b["a"], b["spans"][::-1]))
            self.assertNotIn(tuple(a["a"]), same)
            self.assertNotIn(tuple(a["b"]), same)
        orders = [job for job in self.plan["jobs"] if job[:3] == ["four", 64, "cross"]]
        for i in range(len(ARMS)):
            assignments = orders[i::len(ARMS)]
            self.assertEqual({job[3] for job in assignments}, set(ARMS))
            for job in assignments:
                self.assertEqual(pairs(self.plan["cases"], job)[0], crossover[job[4]])

    def test_nonmonotone_tradeoff(self):
        def totals(cache, arm):
            chosen = [group for job, group in zip(self.plan["jobs"], self.forecasts)
                      if job[1:4] == [cache, "same", arm]]
            return [sum(r[j].get("bytes", 0) for r in chosen) for j in range(4)]
        self.assertEqual(totals(64, "words"), [717625, 662378, 662378, 662378])
        self.assertEqual(totals(64, "combined"), [718920, 21618, 21618, 21618])
        self.assertLess(sum(totals(64, "combined")), sum(totals(64, "cursor")))
        self.assertGreater(sum(totals(11, "combined")), sum(totals(11, "cursor")))

    def test_admission_under_pressure(self):
        events = records(["packed_batch words=2 source=13501 target=13881 fixed=4208",
                          "packed_scratch source=local requested=18089"])
        self.assertEqual(accounting(events, 11, 97528-18089)["packed"], 1)
        with self.assertRaisesRegex(ValueError, "reservation mismatch"):
            accounting(events, 11, 97529-18089)
        events["packed_filter"].append(dict(mode="progressive", visits=1))
        events["packed_admission"].append(dict(mode="immediate", state="created", bytes=1024))
        with self.assertRaisesRegex(ValueError, "capacity exceeded"):
            work(dict(packed=1, seeks=0), events, 11, "combined", 97528-18089)

    def test_processing_validation(self):
        self.assertEqual(summary([8, 9, 7, 8]), dict(n=4, total=32, p50=8, p95=9, p99=9))
        item = dict(job=["first", 64, "cross", "rank", 2], samples=["sample ns=1"])
        with self.assertRaisesRegex(ValueError, "wrong sample count"):
            check(item, self.plan["cases"], {})
