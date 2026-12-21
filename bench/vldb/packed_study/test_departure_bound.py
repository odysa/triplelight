"""Exhaustive forward partitions and a two-chain separation for departure prices."""
from itertools import accumulate, permutations, product
from random import Random
import unittest

from departure_bound import MODES, SCALE, Problem
from output_schedule import Trace
from pool_bound import SCALE as CUT_SCALE, dual


def partitions(trace, budget):
    """Enumerate run boundaries and explicitly mark every interval in every live prefix."""
    n = len(trace.sizes)
    order = trace.order()
    links = sorted(trace.edges())
    for selected in product((0, 1), repeat=len(links)):
        retained = {i for i, yes in zip(links, selected) if yes}
        waits = [0]*n
        releases = [0]*n
        for i, width in enumerate(trace.sizes):
            j = i
            while j in retained:
                j += 1
            releases[trace.arrival[j]] += width
            for t in range(trace.arrival[i]+1, trace.arrival[j]+1):
                waits[t] += width
        valid = max(waits+releases+[0]) <= budget
        charges = dict.fromkeys(MODES, 0)
        for i, z, live in zip(order, releases, waits):
            width = trace.sizes[i]
            charges["bytes"] += 2*live*width
            charges["quadratic"] += 2*live*z
            charges["terminal"] += 2*live*(z if i in links else z-width)
        yield n-len(retained), max(releases+[0]) <= budget, valid, waits, charges


def alternating(m):
    """Two sorted chains interleaved in time. Return both integer and LP witnesses."""
    b, length = 3*m, 2*m+1
    n = 2*b*length
    trace = Trace(tuple(range(0, n, 2))+tuple(range(1, n, 2)), (1,)*n)
    return trace, b, length


def explicit(problem, fixed, mode, price, scale):
    """Evaluate every feasible last run by walking backward. No line envelope."""
    tariff = [p+2*price*a for p, a in zip(fixed, problem.arrivals(mode))]
    prefix = list(accumulate(tariff))
    times, sizes = problem.trace.arrival, problem.trace.sizes
    best = [0]
    for end, when in enumerate(times):
        width = sizes[end]
        total = best[-1]+scale
        waiting = squared = 0
        for first in range(end-1, -1, -1):
            width += sizes[first]
            if times[first] > times[first+1] or width > problem.budget:
                break
            waiting += sizes[first]*(prefix[when]-prefix[times[first]])
            squared += sizes[first]**2
            charge = 0 if mode == "bytes" else price*(squared+(width-sizes[end])**2)
            total = min(total, best[first]+scale+waiting+charge)
        best.append(total)
    return best[-1]-problem.budget*sum(tariff)


def exact_pair(n, budget):
    """After every arrival explore releasing its whole stream and retaining it."""
    state = {(0, 0): 0}
    for t in range(1, n+1):
        updated = {}
        for (current, other), runs in state.items():
            if current+1 <= budget:
                key = other, 0
                updated[key] = min(updated.get(key, n), runs+1)
            if current+other+1 <= budget and t < n-1:
                key = other, current+1
                updated[key] = min(updated.get(key, n), runs)
        state = updated
    return state[(0, 0)]


def loads(n, end):
    pending = [0, 0]
    runs = maximum = 0
    cuts = []
    for event in range(1, n+1):
        i = event % 2
        pending[i] += 1
        if end(event) or event >= n-1:
            runs += 1
            maximum = max(maximum, pending[i])
            pending[i] = 0
        cuts.append(sum(pending))
    return cuts, maximum, runs


class Departure(unittest.TestCase):
    def test_zero_prices_match_existing_bound(self):
        trace = Trace((0, 3, 5, 1, 2, 4), (1, 3, 2, 5, 1, 3))
        fixed = [0, 9, 0, 1, 3, CUT_SCALE//8]
        # Old prices are charged just after the event, new ones just before.
        self.assertEqual(Problem(trace, 6).point("terminal", 0, fixed, CUT_SCALE).value,
                         dual(trace, fixed[1:]+[0], 6)[0])

    def test_every_small_schedule(self):
        checked = feasible = 0
        price = SCALE//37
        fixed = [0, SCALE//11, 1, SCALE//7, 0]
        for times in permutations(range(5)):
            for widths in product((1, 3), repeat=5):
                trace = Trace(times, widths)
                best = [dict.fromkeys(MODES, 5*SCALE) for _ in range(2)]
                exact = 5
                for runs, capped, fits, live, charges in partitions(trace, 4):
                    if fits:
                        exact = min(exact, runs)
                        feasible += 1
                    debit = sum(x*p for x, p in zip(live, fixed))
                    for mode in MODES:
                        for kind in range(1+int(capped)):
                            best[kind][mode] = min(best[kind][mode],
                                                   runs*SCALE+price*charges[mode]+debit)
                for capped in (False, True):
                    problem = Problem(trace, 4, capped)
                    for mode, value in best[capped].items():
                        point = problem.point(mode, price, fixed)
                        mass = sum(x for i, x in enumerate(widths) if mode != "terminal" or
                                   i+1 < len(times) and times[i] < times[i+1])
                        self.assertEqual(point.value, value-problem.budget*(sum(fixed)+2*price*mass))
                        self.assertLessEqual(point.value, exact*SCALE)
                        checked += 1
        self.assertEqual(checked, 23_040)
        self.assertGreater(feasible, 0)

    def test_two_alternating_chains(self):
        for m in range(1, 9):
            trace, budget, length = alternating(m)
            n = len(trace.sizes)
            total_live = [0]*n
            cost = 0
            for shift in range(1, budget+1):
                live, width, runs = loads(n, lambda t: ((t+1)//2-shift) % budget == 0)
                self.assertLessEqual(width, budget)
                total_live = [x+y for x, y in zip(live, total_live)]
                cost += runs
            self.assertLessEqual(max(total_live), budget*(budget-1))
            self.assertEqual(cost, 2*budget+n-2)
            live, width, runs = loads(n, lambda t: t % length == 0)
            self.assertEqual(max(live), budget)
            self.assertEqual(width, length)
            self.assertEqual(runs, n//length+1)
            self.assertEqual(exact_pair(n, budget), runs)
            scale = 3*length**2
            problem = Problem(trace, budget)
            lower = problem.point("quadratic", 1, scale=scale)
            self.assertEqual(lower.value, scale*(runs-1))
            # Prices just below/above the maximizing integer may tie.
            optimum = problem.search("quadratic", scale)[0]
            self.assertEqual(optimum, lower.value)
            if m > 1:
                self.assertGreater(optimum*budget, cost*scale)
            else:
                # At m=1 the run cap itself gives n/L.
                self.assertEqual(problem.capacity, n//length)
            # One fixed price at the first overloaded cut closes the
            # integrality gap left by the scalar quadratic price alone.
            fixed = [0]*n
            fixed[2*length-2] = 1
            scale *= budget+1
            for capped in (False, True):
                problem = Problem(trace, budget, capped)
                result = problem.point("quadratic", budget+1, fixed, scale)
                self.assertEqual(result.value, (runs-1)*scale+m)
                self.assertEqual(-(-result.value//scale), runs)

    def test_point_search_against_all_prices(self):
        for times in permutations(range(4)):
            trace = Trace(times, (1, 3, 2, 1))
            problem = Problem(trace, 4)
            exact = min(k for k, _, valid, *_ in partitions(trace, 4) if valid)
            for mode in MODES:
                best, p = problem.search(mode, 256)
                self.assertEqual(problem.point(mode, p, scale=256).value, best)
                self.assertEqual(best, max(problem.point(mode, i, scale=256).value
                                           for i in range(problem.limit(mode, 256)+2)))
            self.assertLessEqual(problem.joint(exact, rounds=4)["lower"], exact)

    def test_early_expiry_and_counterexample_to_discount_dominance(self):
        # Deleting a line at a continuous crossing alone gives 179.
        trace = Trace((0, 1, 2), (3, 4, 3))
        p = Problem(trace, 9, capped=True).point("terminal", 2, [8, 8, 5], 256)
        self.assertEqual((p.value, p.live), (155, [0, 0, 4]))
        # Removing mandatory terminal mass may decrease even the rounded
        # lower bound. Infeasible splits can exceed the budget at those cuts.
        trace = Trace((0, 3, 1, 4, 6, 2, 5), (2, 1, 2, 4, 1, 4, 4))
        p = Problem(trace, 8)
        self.assertEqual(p.search("quadratic", 256), (776, 2))
        self.assertEqual(p.search("terminal", 256), (768, 0))
        self.assertEqual(p.capacity, 3)

    def test_active_windows_against_explicit_runs(self):
        rng = Random(31)
        total = 0
        for size, chains in product((13, 40, 83), (1, 2, 7)):
            for _ in range(30):
                order = sorted(range(size), key=lambda _: rng.randrange(chains))
                widths = tuple(rng.randrange(1, 14) for _ in order)
                problem = Problem(Trace(tuple(order), widths), rng.randrange(15, 85), True)
                fixed = [rng.randrange(40) for _ in order]
                for mode in MODES:
                    p = rng.randrange(9)
                    scale = rng.randrange(1, 40000)
                    expected = explicit(problem, fixed, mode, p, scale)
                    result = problem.point(mode, p, fixed, scale)
                    self.assertEqual(expected, result.value)
                    total += 1
        self.assertEqual(total, 810)

    def test_empty_and_refusals(self):
        self.assertEqual(Problem(Trace((), ())).joint(0)["lower"], 0)
        problem = Problem(Trace((0,), (1,)))
        for mode, p, fixed in (("x", 0, [0]), ("bytes", -1, [0]), ("quadratic", 0, [-1]),
                               ("terminal", 1, []), ("bytes", 1.2, [0])):
            with self.assertRaises(ValueError):
                problem.point(mode, p, fixed)
