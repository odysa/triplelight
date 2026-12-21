"""Exhaustive finite vacancy checks using explicit live intervals and independent splits."""
from itertools import permutations, product
import json
import unittest

from check_output import RESULTS
from output_schedule import Trace
from page_check import verify_prices
from page_cycle import Cycle, N
from page_prices import Prices, vacancy


def plans(trace):
    n = len(trace.sizes)
    edges = sorted(trace.edges())
    for flags in product((False, True), repeat=len(edges)):
        chosen = {i for i, flag in zip(edges, flags, strict=True) if flag}
        start = 0
        runs = []
        for rank in range(n):
            if rank not in chosen:
                runs.append((start, rank+1))
                start = rank+1
        yield runs


def replay(trace, runs, staged):
    times = trace.arrival
    live = [0]*len(times)
    extra = [0]*len(times)
    for first, end in runs:
        before = 0
        for rank in range(first, end):
            n = rank-first+1
            body = sum(trace.sizes[first:rank+1])-36*n
            pages = -(-body//512)-(-36*n//512)
            if rank+1 < end:
                for t in range(times[rank]+1, times[rank+1]+1):
                    live[t] += pages
            if rank+1 < end or staged and rank > first:
                extra[times[rank]] = pages-before
            before = pages
    return sum(live), max(a+b for a, b in zip(live, extra, strict=True))


class Vacancies(unittest.TestCase):
    def check(self, trace, market):
        n = len(trace.sizes)
        arcs = {(i, arc.stop): arc for i in range(n) for arc in market.arcs(trace, i)}
        opt, weighted = n, []
        for runs in plans(trace):
            area, peak = replay(trace, runs, market.staged)
            if any(pair not in arcs for pair in runs):
                self.assertGreater(peak, market.budget)
                continue
            self.assertEqual(area, sum(arcs[pair].area for pair in runs))
            weight = area+sum(arcs[pair].correction for pair in runs)
            weighted.append((weight, len(runs)))
            if peak <= market.budget:
                self.assertLessEqual(weight, n*market.budget)
                opt = min(opt, len(runs))
        for price in (1, 7):
            objective = min(w+price*k for w, k in weighted)-market.budget*n
            value = market.lower(trace, price)
            self.assertEqual(value, max(min(k for _, k in weighted), -(-objective//price)))
            self.assertLessEqual(value, opt)

    def test_arbitrary_widths_and_early_retirements(self):
        # All 3,840 traces. The second potential need not be convex or positive.
        for potential in (vacancy(beta=1, budget=5), (1, -3, 2, 4, -2, 3)):
            for staged in (False, True):
                market = Prices(potential, staged)
                for arrival in permutations(range(5)):
                    for widths in product((64, 649), repeat=5):
                        self.check(Trace(arrival, widths), market)

    def test_outsized_singleton_and_directory_growth(self):
        for staged in (False, True):
            market = Prices(vacancy(budget=3), staged)
            self.check(Trace((0, 1, 2), (63, 6207, 63)), market)
            trace = Trace(tuple(range(16)), (63,)*16)
            arcs = list(market.arcs(trace, 0))
            self.assertEqual(arcs[-1].stop, 16)
            self.assertEqual(arcs[-1].area, 14*2+3)
            small = Prices(vacancy(budget=2), staged)
            self.assertEqual(small.lower(trace, 1), 2)
            prefix = Trace(tuple(range(15)), (63,)*15)
            self.assertEqual(small.lower(prefix, 1), 2 if staged else 1)

    def test_bound_class_and_periodic_witnesses(self):
        data = json.loads((RESULTS/"vldb-pos-pages-v1/certificate.json").read_bytes())
        self.assertEqual(data["frames"], N)
        for staged, group in enumerate(("direct", "staged")):
            part = data[group]
            self.assertEqual(verify_prices(part, bool(staged)), part["stationary_ceiling"])
            row = part["schedule"]
            cycle = Cycle(row["period"], row["stride"])
            self.assertEqual(cycle.result(bool(staged)), row)
            self.assertEqual(part["replay"]["direct_overflows"], 0)
        self.assertEqual(data["direct"]["replay"]["staged_overflows"], 104135)
        with self.assertRaises(ValueError):
            Cycle(47, 26).result(staged=True)

    def test_no_terminal_bypass_within_the_retained_prefix(self):
        trace = Trace((0, 1, 2), (513, 513, 513))
        for staged in (False, True):
            market = Prices(vacancy(budget=2), staged)
            lengths = [arc.stop for arc in market.arcs(trace, 0)]
            self.assertEqual(lengths, [1] if staged else [1, 2])
