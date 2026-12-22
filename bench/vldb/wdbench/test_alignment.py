"""Adversarial descriptor counts, budget monotonicity, boundary ties and frozen native controls."""
from itertools import accumulate
import unittest

from aligned_groups import Counts, counts, organize, select
from alignment_check import reach, verify
from alignment_exhaustive import exhaustive
from alignment_study import certify, native


class Alignment(unittest.TestCase):
    def test_two_optional_boundaries_may_conflict(self):
        q = counts([0,1,3,4],(0,1,2,3),3)
        self.assertEqual((q.total,q.align_left,q.align_right,q.scalar),(2,2,2,3))
        self.assertEqual(select(q,2).descriptors,2)
        self.assertEqual(select(q,3).descriptors,0)

    def test_both_crossings_forced(self):
        for weights,cap,calls,descriptor in [([2,1,1,2],3,2,4),([1,2,2,1],3,2,4),([1,1,1],3,1,3)]:
            axis = list(accumulate(weights,initial=0))
            n = len(weights)
            row = certify(axis,(0,1,n-1,n),cap)
            q = Counts(*row[:6])
            self.assertEqual(q.total,calls)
            self.assertEqual((q.align_left,q.align_right),(calls+1,calls+1))
            self.assertEqual(select(q,calls).descriptors,descriptor)

    def test_both_greedy_orders_miss_the_same_improvement(self):
        row = certify(range(5),(0,0,2,4),3)
        self.assertEqual(row[6:8],[2,2])
        self.assertEqual(row[8],2)
        self.assertEqual(list(organize(range(5),(0,0,2,4),3,"both")),[(0,2),(2,4)])
        # A smaller request can require more descriptors if its allowed
        # call count is also tightened to its own minimum.
        short = counts(range(5),(0,0,2,3),3)
        self.assertEqual(select(short,short.total).descriptors,2)
        self.assertEqual(select(short,2).descriptors,0)
        middle = certify(range(6),(0,2,3,5),4)
        self.assertEqual(middle[6:8],[3,3])
        self.assertEqual(select(Counts(*middle[:6]),2).descriptors,2)

    def test_clipping_a_fixed_plan_never_costs_more(self):
        axis = [0,3,4,6,9,11,15,16,18]
        full = (0,3,6,8)
        for cap in range(4,19):
            q = counts(axis,full,cap)
            selected = select(q,q.total)
            plan = list(organize(axis,full,cap,selected.align))
            for a in range(4):
                for b in range(6,9):
                    region = (a,3,6,b)
                    clipped = [(max(i,a),min(j,b)) for i,j in plan if max(i,a)<min(j,b)]
                    calls,cost = verify(axis,region,cap,clipped)
                    self.assertLessEqual(calls,q.total)
                    self.assertLessEqual(cost,selected.descriptors)
                    self.assertLessEqual(select(counts(axis,region,cap),q.total).descriptors,cost)

    def test_bad_capacity_or_invoice(self):
        with self.assertRaises(ValueError):
            counts([0,1,4],(0,1,2,2),2)
        with self.assertRaises(ValueError):
            reach([0,1,4],(0,1,2,2),2)
        with self.assertRaises(ValueError):
            verify(range(4),(0,1,2,3),3,[(0,1),(2,3)])
        with self.assertRaises(ValueError):
            select(Counts(1,1,1,2,2,1),1)

    def test_all_small_partitions_and_native(self):
        result = exhaustive(4)
        self.assertTrue(all(result[f"minimum_{x}"]>0 for x in (0,2,3,4)))
        self.assertGreater(result["beats_both"],0)
        self.assertEqual(len(native()),48)
