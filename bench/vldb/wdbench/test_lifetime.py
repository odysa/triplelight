"""Exhaust small one-slot schedules with irregular frames and changing demand clips."""
from itertools import accumulate, combinations
from random import Random
import unittest

from lifetime import MODES, options, steps
from lifetime_study import schedule
from source_budget import Cost, Scenario
from source_cache import Request
from source_fences import NET_POOL


def grouped(axis, left, right, cap):
    counts = {left: 0}
    for r in range(left+1, right+1):
        counts[r] = 1 + min(counts[k] for k in range(left, r) if axis[r]-axis[k] <= cap)
    return counts.get(right, 0)


def exhaustive(rows, baseline, target):
    # Enumerate every legal chronological chain without dynamic programming.
    choices = []
    def walk(start, calls, saved, used, billed):
        if calls <= target:
            choices.append((-saved, calls, used, billed))
        for a, b, offers in rows:
            if a >= start:
                for delta, value, charge in offers:
                    walk(b+1, calls+delta, saved+value, used+1, billed+charge)
    walk(0, baseline, 0, 0, 0)
    if not choices:
        return None
    saved, calls, used, billed = min(choices)
    return dict(calls=calls, bytes_saved=-saved, lifetimes=used, total_charges=billed)


def physical(axis, requests, q, header, arm, maximum, *, exact=False):
    ranges = [r.core if exact else r.plan.outer for r in requests]
    def price(index, held, fragment=None):
        cap = maximum-held
        low, high = ranges[index]
        if fragment is None:
            return grouped(axis, low, high, cap)
        a, b = fragment
        return grouped(axis, low, min(high, a), cap)+grouped(axis, max(low, b), high, cap)
    idle = [price(i, q if arm == "prepaid" else 0) for i in range(len(requests))]
    keys = [r.plan.origin for r in requests]
    alternatives = []
    for i, j in combinations(range(len(requests)), 2):
        if keys[i] != keys[j] or arm == "next" and keys[i] in keys[i+1:j]:
            continue
        first, stop = requests[i].core
        possibilities = []
        for a, b in combinations(range(first, stop+1), 2):
            if arm == "whole" and (a, b) != (first, stop):
                continue
            if arm != "arbitrary" and a != first and b != stop:
                continue
            debit = header+axis[b]-axis[a]
            if debit > q:
                continue
            paid = q if arm in ("epoch", "prepaid") else debit
            delta = saved = 0
            for k in range(i, j+1):
                hit = k > i and keys[k] == keys[i]
                delta += price(k, paid, (a, b) if hit else None) - idle[k]
                if hit:
                    saved += sum(axis[n+1]-axis[n] for n in range(*requests[k].core) if a <= n < b)
            possibilities.append((delta, saved, paid))
        alternatives.append((i, j, possibilities))
    return alternatives, sum(idle)


def fixture(spans, keys, maximum, uncertain=False):
    # Scale the admission floor to one test byte. Every legal cap below
    # remains large enough for every frame in the generated instances.
    fee = Cost(NET_POOL-maximum, 1)
    return [Request(Scenario(True, key, (a+1, b-1), (a-int(uncertain), b+int(uncertain)), fee, fee), (a, b))
            for (a, b), key in zip(spans, keys)]


class Lifetime(unittest.TestCase):
    def test_exhaustive_schedules(self):
        generator = Random(228)
        grid = [0, 6, 11, 16, 23]
        for trial in range(10):
            axis = list(accumulate([0]+[generator.randint(1, 5) for _ in range(8)]))
            requests = fixture([(1, 5), (3, 6), (2, 6), (2, 7), (1, 4), (2, 6)],
                               [0, 1, 0, 1, 0, 0], 36, uncertain=trial % 3 == 1)
            if trial % 2:
                requests.reverse()
            result = options(axis, requests, grid, header=2, width=4)
            budget = result["empty"][0]
            for level, q in enumerate(grid):
                for arm in MODES:
                    rules = result["cells"][level][arm]
                    idle = result["empty"][level] if arm == "prepaid" else budget
                    observed = schedule(rules, idle, budget)
                    control = "arbitrary" if arm == "outer" else arm
                    rows, count = physical(axis, requests, q, 2, control, 36, exact=arm == "outer")
                    for label, budgeted in (("neutral", budget), ("strict", budget-1)):
                        best = exhaustive(rows, count, budgeted)
                        if arm == "outer":
                            if best:
                                self.assertIsNotNone(observed[label])
                                self.assertGreaterEqual(observed[label]["bytes_saved"], best["bytes_saved"])
                        else:
                            self.assertEqual(observed[label], best)

    def test_touching_intervals_and_use_of_call_slack(self):
        rows = [(0, 1, [(2, 11, 4)]), (1, 2, [(-2, 21, 6)]), (2, 3, [(-2, 14, 8)])]
        self.assertEqual(schedule(rows, 6, 6), {
            "neutral": dict(calls=6, bytes_saved=25, lifetimes=2, total_charges=12),
            "strict": dict(calls=4, bytes_saved=21, lifetimes=1, total_charges=6)})

    def test_nonlinear_capacity_steps(self):
        history = [1,1,1,4,4,5,5,5,5,5,12]
        self.assertEqual(steps(history.__getitem__, 10), [(0,1), (3,3), (5,1), (10,7)])
