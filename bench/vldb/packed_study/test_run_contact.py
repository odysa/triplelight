"""Independent partitions, endpoint choices and feasible physical placements on tiny keys."""
from itertools import product
from random import Random
import unittest
from unittest.mock import patch

from run_contact import CALLS, TARGETS, Chain, Credit, Endpoint, audit
from run_pressure import thresholds
from run_price import maximize
from test_carry_cuts import packed
from test_wd_carry import keys, requests


def partitions(widths, cap):
    cheapest = {}
    for mask in range(1 << (len(widths)-1)):
        groups = [widths[0]]
        for i, w in enumerate(widths[1:]):
            if mask >> i & 1:
                groups.append(w)
            else:
                groups[-1] += w
        excess = sum(max(0, w-cap) for w in groups)
        n = len(groups)
        cheapest[n] = min(cheapest.get(n, excess), excess)
    count = min(k for k in cheapest if not cheapest[k])
    return [cheapest[k] for k in range(count, 0, -1)]


def physical(counts, links, widths, donors, split, cap):
    """Allow any known consecutive donor chain, even if it spans a primary cut."""
    ordered = keys(counts, links)
    best = {t: [0, 0, 0] for t in TARGETS}
    for chosen in product(*[(0, 1) if d else (0,) for d in donors]):
        stored = sum(w-22 for x, w in zip(chosen, widths) if x)
        for c in CALLS:
            charges = [0, 0, 0]
            before = None
            for group in ordered:
                first = group[0]
                reset = donors[first] and donors[first]+c > widths[first]-22
                served = group[1:] if before == first and not reset else group
                before = group[-1]
                inline = tuple(widths[i] for i in served)
                shared = tuple(22 if chosen[i] else widths[i] for i in served)
                base = sum(shared)-sum(inline)+c*(requests(shared, cap)-requests(inline, cap))
                direct = sum(donors[i]+c for i in served if chosen[i])
                overlap = sum(split[j]+c for i, j in zip(served, served[1:])
                              if chosen[i] and chosen[j] and counts[i] == counts[j] == 1)
                charges[0] += base+direct
                charges[1] += base+direct-overlap
                charges[2] += base+direct-overlap
            for trial in TARGETS:
                if trial[0] == c:
                    _, a, b = trial
                    for arm, w in enumerate(charges):
                        best[trial][arm] = max(best[trial][arm], 2*(b*stored-a*w))
    return best


class Pressure(unittest.TestCase):
    def test_all_partitions(self):
        gen = Random(6752)
        for _ in range(600):
            cap = gen.randrange(10, 90)
            widths = [gen.randint(1, cap) for _ in range(gen.randint(1, 11))]
            oracle = partitions(widths, cap)
            result = thresholds(widths, cap, len(oracle), len(oracle)-1)
            self.assertEqual([y for x, y in result], oracle)

    def test_fragmented_group(self):
        self.assertEqual(thresholds([90]*5, 225, 3, 2), [(0, 0), (0, 45), (225, 225)])
        words = packed([1]*5, [1]*4, [90]*5, [170, 0, 0, 0, 0])
        data = audit(words, 5*256, [225])
        row = next(r for r in data["additions"] if r[1:5] == [64, 16, 1, 0])
        self.assertEqual(row[5:9], [2048, 2048, 698, 698])

    def test_bridge_can_pay_when_neither_side_can(self):
        words = packed([1, 1, 2, 1, 1], [1]*4, [100]*5, [0, 0, 74, 0, 0])
        data = audit(words, 5*256, [222])
        row = next(r for r in data["additions"] if r[1:5] == [64, 16, 1, 0])
        self.assertEqual(row[5:], [4096, 4096, 4096, 412, 2, 2, 1])

    def test_endpoint_enumerator(self):
        gen = Random(155)
        for _ in range(100):
            n = gen.randint(2, 7)
            ends = [Endpoint(i, gen.randint(7, 150), gen.randint(-5000, 1000))
                    for i in range(n+1)]
            trial = (64, 16, 1)
            prices = {trial: [0], (64, 1, 1): [0]}
            grants = [Credit(prices, 0, trial, 50, [(0, 0), (0, gen.randint(20, 180))])
                      for _ in range(n)]
            chain = Chain()
            for i, grant in enumerate(grants):
                chain.append(ends[i], ends[i+1], grant)
            best = 0
            for bits in product((0, 1), repeat=n+1):
                value = sum(e.reward*x-max(0, e.reward) for x, e in zip(bits, ends))
                use = [x*e.saving for x, e in zip(bits, ends)]
                value += sum(g.most(use[i]+use[i+1]) for i, g in enumerate(grants))
                best = max(best, value)
            self.assertEqual(chain.report()[3], best)

    def test_physical(self):
        gen = Random(22956)
        positive = 0
        for _ in range(100):
            n = gen.randint(4, 9)
            counts = [gen.choice((1, 1, 1, 1, 1, 2)) for _ in range(n)]
            links = [gen.choice((0, 1, 1, 1, 1, 1)) for _ in range(n-1)]
            widths = [gen.randrange(283, 476, 32) for _ in range(n)]
            split = [gen.randrange(283, 444, 32) for _ in range(n+1)]
            donors = [x+y if gen.randrange(5) else 0 for x, y in zip(split, split[1:])]
            for i, count in enumerate(counts):
                if count > 1:
                    donors[i] = gen.choice((0, 47, 252, 360, 480))
            cap = gen.randint(960, 1230)
            words = packed(counts, links, widths, donors)
            oracle = physical(counts, links, widths, donors, split, cap)
            before = {(c, a, b): scores for c, a, b, *scores
                      in maximize(words, n*256, TARGETS)["scores"]}
            results = audit(words, n*256, [cap])
            for _, c, a, b, arm, _, _, _, extra, *_ in results["additions"]:
                value = oracle[c, a, b][arm]
                positive += value > before[c, a, b][arm]
                self.assertLessEqual(value, before[c, a, b][arm]+extra)
        self.assertGreater(positive, 0)

    def test_limits(self):
        words = packed([1]*5, [1]*4, [90]*5, [170]*5)
        for name in ("LONGEST", "TRANSITIONS"):
            with patch("run_contact."+name, 0), self.assertRaises(ValueError):
                audit(words, 5*256, [225])
        with self.assertRaisesRegex(ValueError, "profile"):
            thresholds([42, 42], 100, 2, 1)


if __name__ == "__main__":
    unittest.main()
