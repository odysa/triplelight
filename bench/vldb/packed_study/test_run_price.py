"""Explicit tiny placements and donor partitions for the priced optimistic model."""
from functools import lru_cache
from itertools import product
from random import Random
import unittest

from run_price import credit, maximize, upper
from test_carry_cuts import packed
from test_run_calls import exact_pair
from test_wd_carry import keys, requests


def placements(donors, k, start=0):
    if start == len(donors):
        yield ()
        return
    yield from placements(donors, k, start+1)
    for end in range(start+1, min(len(donors), start+k)+1):
        if not donors[end-1]:
            break
        for rest in placements(donors, k, end):
            yield ((start, end), *rest)


def oracle(counts, links, widths, donors, full, trials, k, limit):
    """Try every selected interval, partition boundary and assignment of carries."""
    totals = [[0]*3 for _ in trials]

    @lru_cache(maxsize=None)
    def part(i, j, incoming, outgoing):
        s = sum(widths[t]-22 for t in range(i, j))
        if i+1 == j and not (incoming or outgoing):
            return [2*max(donors[i]+c-s, counts[i]*(donors[i]+c-s)) for c, _, _ in trials]
        if (j > full or not all(links[i:j-1]) or max(counts[i:j]) > 1
                or any(w not in range(283, 2076, 32) for w in widths[i:j])):
            return None
        choices = exact_pair(donors[i:j])
        if not choices or min(sum(p[int(incoming):]) for p in choices) > limit:
            return None
        if not incoming and not outgoing:
            cost = 2*min(map(sum, choices))
        else:
            cost = sum(donors[i:j])
            if not incoming:
                cost += min(p[0] for p in choices)
            if not outgoing:
                cost += min(p[-1] for p in choices)
        return [cost+2*(c-s) for c, _, _ in trials]

    for chunks in placements(donors, k):
        if not chunks:
            continue
        stored = sum(widths[t]-22 for i, j in chunks for t in range(i, j))
        edges = [(0, 1) if first[1] == second[0] and links[first[1]-1] else (0,)
                 for first, second in zip(chunks, chunks[1:])]
        for choice in product(*edges):
            carry = (0, *choice, 0)
            work = [part(i, j, carry[t], carry[t+1]) for t, (i, j) in enumerate(chunks)]
            if None in work:
                continue
            start = 2 if any(carry) else int(any(j-i > 1 for i, j in chunks))
            for t, (_, a, b) in enumerate(trials):
                score = 2*b*stored-a*sum(w[t] for w in work)
                for arm in range(start, 3):
                    totals[t][arm] = max(totals[t][arm], score)
    return [[*trial, *values] for trial, values in zip(trials, totals, strict=True)]


def primary(counts, links, widths, donors, cap, c):
    total = 0
    prev = None
    for ranks in keys(counts, links):
        first = ranks[0]
        reset = donors[first] and donors[first]+c > widths[first]-22
        served = ranks[1:] if first == prev and not reset else ranks
        total += requests(tuple(widths[i] for i in served), cap)
        total -= requests(tuple(22 if donors[i] else widths[i] for i in served), cap)
        prev = ranks[-1]
    return total


class Priced(unittest.TestCase):
    def test_placements(self):
        gen = Random(8761)
        trials = [(0, 8, 1), (64, 3, 2), (256, 4, 9)]
        for _ in range(300):
            n = gen.randint(1, 6)
            counts = [gen.choice((1, 1, 1, 1, 1, 2, 4)) for _ in range(n)]
            links = [gen.choice((0, 1, 1, 1, 1)) for _ in range(n-1)]
            widths = [gen.randrange(283, 956, 32) for _ in counts]
            split = [gen.randrange(283, 444, 32) for _ in range(n+1)]
            donors = [x+y for x, y in zip(split, split[1:])]
            donors[gen.randrange(n)] = gen.choice((0, 27, 566, 577, 598, 3478, 4150))
            k = gen.randint(1, 4)
            limit = gen.choice((650, 820, 1132, 1320, 12342))
            rows = 256*n-gen.getrandbits(1)
            result = maximize(packed(counts, links, widths, donors), rows, trials, k, limit)
            self.assertEqual(result["scores"], oracle(counts, links, widths, donors,
                                                       rows//256, trials, k, limit))

    def test_fixed_reset_credit(self):
        gen = Random(3495)
        calls = (0, 64, 256)
        for _ in range(500):
            counts = [gen.choice((1, 1, 1, 2, 3)) for _ in range(10)]
            links = [gen.choice((0, 1, 1, 1, 1)) for _ in range(9)]
            widths = [gen.randint(27, 150) for _ in counts]
            donors = [gen.choice((0, 70, 100, 120)) for _ in counts]
            result = credit(packed(counts, links, widths, donors), 300, calls)
            values = {str(c): primary(counts, links, widths, donors, 300, c) for c in calls}
            self.assertEqual(result["fixed"], values)
            self.assertLessEqual(max(values.values()), result["ceiling"])

    def test_carry_is_helpful(self):
        words = packed([1]*6, [1]*5, [411]*6, [566]*6)
        result = maximize(words, 1536, [(0, 8, 1)], k=2, limit=1132)
        self.assertEqual(result["scores"][0][3:], [0, 1260, 10316])
        self.assertEqual(upper(result, {"0": 0})["0"], [[0, [8, 1]], [630, [8, 1]], [2334, None]])

    def test_incompatible_endpoints_are_optimistic(self):
        words = packed([1]*3, [1, 1], [411]*3, [598]*3)
        score = maximize(words, 768, [(0, 1, 1)], k=1)["scores"][0][-1]
        self.assertEqual(score, 2308)
        exact = min(map(sum, exact_pair([598]*3)))
        self.assertEqual(2*(2*389*3-exact), 2276)
        self.assertGreater(score, 2276)

    def test_caps_and_partial(self):
        words = packed([1]*3, [1, 1], [411]*3, [566]*3)
        trial = [(0, 8, 1)]
        for rows, limit, positive in ((768, 1132, True), (768, 1131, True), (767, 1132, True),
                                      (768, 848, False)):
            result = maximize(words, rows, trial, k=3, limit=limit)
            fresh = result["scores"][0][-2]
            self.assertEqual(fresh > 0, positive)
            self.assertEqual(fresh, 2894 if rows == 768 and limit == 1132 else 420*positive)
        with self.assertRaisesRegex(ValueError, "panel"):
            maximize(words, 512, trial)


if __name__ == "__main__":
    unittest.main()
