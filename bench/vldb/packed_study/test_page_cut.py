"""Explicit simultaneous partition checks independent of both optimization workers."""
from itertools import permutations, product
import unittest

from output_schedule import Trace
from page_cut_check import UNIT, direct


def enumerate_cost(trace, staged, rounded, rates, price, capacity):
    n = len(trace.sizes)
    edges = sorted(trace.edges())
    best = n*UNIT
    feasible = n
    for yes in product((False, True), repeat=len(edges)):
        retained = {edge for edge, keep in zip(edges, yes) if keep}
        physical = [0]*n
        raw = [0]*n
        latency = [0]*n
        pending = [0]*n
        penalties = 0
        payload = count = 0
        cap = 0
        for rank, (size, t) in enumerate(zip(trace.sizes, trace.arrival)):
            prior = payload+36*count
            count += 1
            payload += size-36
            held = payload+36*count
            pages = ((payload+511)//512+(36*count+511)//512)*512
            last = rank not in retained
            temporary = last and staged and count > 1
            stop = trace.arrival[rank+1] if not last else t+int(temporary)
            if stop > t:
                cap = max(cap, pages)
            for u in range(t, stop):
                physical[u] += pages
                raw[u] += held
            if not last:
                for u in range(t+1, stop+1):
                    pending[u] += held
                penalties += size*size
            else:
                penalties += prior**2
                if temporary:
                    penalties += 2*size*held
                payload = count = 0
            latency[t] = size
        if cap > capacity:
            continue
        runs = n-len(retained)
        if max(physical) <= capacity:
            feasible = min(feasible, runs)
        penalty = penalties+2*sum(size*(used-capacity) for size, used in zip(latency, pending))
        pay = physical if rounded else raw
        score = sum(h*(u-capacity) for h, u in zip(rates, pay))
        best = min(best, runs*UNIT+price*penalty+score)
    return best, feasible


class PageCuts(unittest.TestCase):
    def test_small_partitions(self):
        budget = 1536
        cuts = [UNIT//7000, 0, 27, UNIT//4657, UNIT//12000]
        price = UNIT//(budget*budget)
        count = 0
        for arrival in permutations(range(5)):
            for sizes in product((58, 652), repeat=5):
                trace = Trace(arrival, sizes)
                for staged, rounded in product((False, True), repeat=2):
                    best, feasible = enumerate_cost(trace, staged, rounded, cuts, price, budget)
                    found, _ = direct(trace, staged, rounded, cuts, price, budget)
                    self.assertEqual(found, best)
                    self.assertLessEqual(found, feasible*UNIT)
                    count += 1
        self.assertEqual(count, 15360)

    def test_singleton_is_separate(self):
        # At time 1 a three-item chain of tiny frames uses exactly two pages
        # at an append. Only one moment has a positive price.
        def staged(s, j):
            return 1024 if s <= 1 <= j and s != j else 0
        self.assertLess(staged(0, 2)-staged(0, 1), staged(1, 2)-staged(1, 1))
