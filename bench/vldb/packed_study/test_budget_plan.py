"""Validate the frozen native source budget matrix before collection."""
from collections import Counter
import unittest

from budget_collect import SEAL
from budget_plan import ARMS, NET, PRESSURE, plan
from role_release import digest


class BudgetDesign(unittest.TestCase):
    def test_schedule_and_live_credits(self):
        data = plan()
        self.assertEqual(digest(data), SEAL)
        self.assertEqual(len(ARMS) * len(PRESSURE) * len(data["cases"]) * data["repeats"], 1176)
        counts, traffic = Counter(), Counter()
        for arm, cases in data["expected"].items():
            for name, records in cases.items():
                fixture = data["cases"][name]
                for row in records:
                    self.assertLessEqual(row["local"], row["credit"])
                    self.assertLessEqual(row["borrowed"], NET)
                    debit = row["local"] + row["borrowed"]
                    if row["packed"]:
                        self.assertTrue(row["minimum"] <= debit <= fixture["ask"])
                        self.assertEqual(fixture["ask"] - debit, fixture["cap"] - row["cap"])
                        counts[arm] += 2
                        traffic[arm] += 2*row["grouped_calls"]
                    else:
                        self.assertEqual((debit, row["cap"], row["grouped_calls"]), (0, 0, 0))
        self.assertEqual([counts[arm] for arm in ARMS], [0,34,84,84,76,76,74,74,66,58,50,42,34,34])
        self.assertEqual([traffic[arm] for arm in ARMS], [0,34,84,84,104,104,100,100,78,64,54,44,34,34])

    def test_source_geometry_and_control_identity(self):
        data = plan()
        self.assertEqual(data["cases"]["wide"]["source_bytes"], 260864)
        self.assertEqual(data["cases"]["empty"]["count"], 0)
        self.assertEqual(data["cases"]["three"]["count"], 21845)
        prices = data["expected"]
        self.assertEqual(prices["split"], prices["split_frame"])
        for name in data["cases"]:
            for before, full in zip(prices["off"][name], prices["262144"][name], strict=True):
                self.assertEqual(dict(full, active=False), before)
