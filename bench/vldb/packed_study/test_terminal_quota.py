"""Bounded brute force for both budgets, including zero slack and physical refusal."""
from itertools import combinations_with_replacement, product
import unittest

from check_quota import verify
from output_schedule import Trace
from terminal_audit import boundary
from terminal_quota import Choice, Quotas, compare, score


def objective(items, bits):
    copied = requests = views = 0
    for item, selected in zip(items, bits, strict=True):
        n = item.direct if selected else item.stage
        copied += item.amount*int(not selected)
        requests += (n+63)//64
        views += n
    return copied, requests+2, views


class Budgets(unittest.TestCase):
    def test_all_subsets(self):
        sample = (Choice(36, 1, 2, True), Choice(36, 64, 65, False),
                  Choice(474, 64, 65, True), Choice(512, 8, 9, True),
                  Choice(620, 65, 62, True), Choice(6171, 129, 126, False))
        tried = 0
        for items in combinations_with_replacement(sample, 4):
            costs = [objective(items, take) for take in product((False, True), repeat=4)]
            raw, calls, views = costs[0]
            for c, v in ((calls, views), (calls-1, views-1), (calls, views+2), (calls+1, views+2)):
                candidates = [x for x in costs if x[1] <= c and x[2] <= v]
                q = Quotas(iter(items), c, v)
                self.assertEqual(q.fits(), bool(candidates))
                if q.fits():
                    row = score(iter(items), q.take, raw)
                    self.assertEqual((row["inserted"], row["calls"], row["views"]), min(candidates))
                    self.assertFalse(any(q.count))
                tried += 1
        self.assertEqual(tried, 504)

    def test_fifo_ties_and_limited_calls(self):
        items = [Choice(36, 64, 65, False)]*5 + [Choice(36, 1, 2, True)]*3
        q = Quotas(items, 12, 328)
        self.assertEqual([q.take(i) for i in items],
                         [True, True, False, False, False, True, True, True])

    def test_physical_budgets(self):
        for source in (boundary(), Trace(tuple(range(41)), (6207,)*41)):
            plans = compare(source, verify)
            for field in ("calls", "views", "inserted"):
                self.assertLessEqual(plans["both"][field], plans["baseline"][field])
            self.assertLessEqual(plans["both"]["inserted"], plans["fixed"]["inserted"])
