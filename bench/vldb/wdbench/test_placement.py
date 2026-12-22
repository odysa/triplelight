"""Compare every placement, every prefix of interest and limited boxes with direct enumeration."""
from itertools import accumulate, combinations
from random import Random
import unittest

from lifetime import Reader, interval_pairs, options
from placement import GOALS, gain, optimum
from placement_check import audit
from placement_search import Exposure, panel
from test_lifetime import fixture, grouped


def offer(axis, requests, dates, span, capacity, header):
    held = header+axis[span[1]]-axis[span[0]]
    difference = peak = saved = 0
    for i in range(dates[0], dates[-1]+1):
        item = requests[i]
        lo, hi = item.plan.outer
        old = grouped(axis, lo, hi, capacity)
        if i in dates[1:]:
            new = (grouped(axis, lo, min(hi, span[0]), capacity-held)
                   +grouped(axis, max(lo, span[1]), hi, capacity-held))
            saved += sum(axis[j+1]-axis[j] for j in range(*item.core) if span[0] <= j < span[1])
        else:
            new = grouped(axis, lo, hi, capacity-held)
        difference += new-old
        peak = max(peak, difference)
    return difference, peak, saved, held


def chains(rows):
    result = {k: -1 for k in GOALS}
    def step(after, price, largest, value):
        if price < 0:
            result["terminal"] = max(result["terminal"], value)
            if not largest:
                result["prefix"] = max(result["prefix"], value)
        for (a,b), items in rows.items():
            if a >= after:
                for delta, high, saved, _ in items:
                    step(b+1, price+delta, max(largest, price+high), value+saved)
    step(0, 0, 0, 0)
    return result


class Placement(unittest.TestCase):
    def test_prefix_debt(self):
        rows = {(0,1): [(2, 2, 14, 5), (-1, 1, 9, 4), (-1, 0, 4, 3)],
                (2,3): [(-3, 0, 7, 9)]}
        result = optimum(rows, 4, 8)
        self.assertEqual((gain(result["terminal"]), gain(result["prefix"])), (21, 11))
        self.assertEqual({k:gain(v) for k,v in result.items()}, chains(rows))

    def test_search_and_censor_against_every_span(self):
        rng = Random(3477)
        for trial in range(16):
            axis = list(accumulate([0]+[rng.randint(1, 5) for _ in range(8)]))
            jobs = fixture([(1,5), (3,6), (2,6), (2,7), (1,4), (2,6)],
                           [0, 1, 0, 1, 0, 0], 36, uncertain=trial % 3 == 1)
            if trial % 2:
                jobs.reverse()
            priced = options(axis, jobs, [0, 23], header=2, width=4)
            prior = {(a,b): v for a,b,v in priced["cells"][1]["outer"]}
            work = Reader(axis, jobs, 23, True)
            full, edges = {}, {}
            for a, b, dates in interval_pairs(jobs):
                first, last = jobs[dates[0]].core
                job = Exposure(work, (first,last), dates, 23, 2)
                full[a,b] = []
                edges[a,b] = []
                for i, j in combinations(range(first,last+1), 2):
                    if axis[j]-axis[i]+2 > 23:
                        continue
                    expected = offer(axis, jobs, dates, (i,j), 36, 2)
                    self.assertEqual(job.precise((i,j)), expected)
                    full[a,b].append(expected)
                    if i == first or j == last:
                        edges[a,b].append(expected)
                self.assertEqual(len(full[a,b]), job.candidates())
            best, known = chains(full), chains(edges)
            for cap in (1, 10000):
                result = panel(axis, jobs, prior, cap=cap, ceiling=23, header=2, base=6)
                self.assertLessEqual(result["evaluated"], cap)
                audit(axis, jobs, result, header=2, ceiling=23, base=6)
                self.assertEqual(any("pending" in r["nodes"] for r in result["tree"]), cap == 1)
                for k in GOALS:
                    self.assertEqual(gain(result["incumbent"][k]), known[k])
                    self.assertLessEqual(gain(result["lower"][k]), best[k])
                    self.assertGreaterEqual(gain(result["upper"][k]), best[k])
                    if cap > 1:
                        self.assertEqual(gain(result["lower"][k]), best[k])
                        self.assertEqual(gain(result["upper"][k]), best[k])

    def test_interior_gain_and_temporary_debt_are_real(self):
        trials = [([0,5,8,10,15,22,25,28,32,37,38], 13, 14, 14),
                  ([0,5,12,18,20,21,28,31,36,39,46], 22, 22, 17)]
        jobs = fixture([(0,2),(0,2),(1,9),(3,6),(3,6),(2,7),(2,8),(1,9)],
                       [0,0,1,2,2,1,1,1], 25)
        for axis, edge, terminal, prefix in trials:
            values = options(axis, jobs, [0,16], header=2, width=4)
            prior = {(a,b): v for a,b,v in values["cells"][1]["outer"]}
            measured = panel(axis, jobs, prior, cap=10000, ceiling=16, header=2,
                             base=values["empty"][0])
            audit(axis, jobs, measured, header=2, ceiling=16, base=values["empty"][0])
            self.assertEqual(gain(measured["incumbent"]["terminal"]), edge)
            expected = dict(terminal=terminal, prefix=prefix)
            brute = {}
            for a, b, dates in interval_pairs(jobs):
                x, y = jobs[dates[0]].core
                brute[a,b] = [offer(axis, jobs, dates, (i,j), 25, 2)
                              for i,j in combinations(range(x,y+1), 2) if axis[j]-axis[i]+2 <= 16]
            self.assertEqual(chains(brute), expected)
            for side in ("lower", "upper"):
                self.assertEqual({k: gain(measured[side][k]) for k in GOALS}, expected)
