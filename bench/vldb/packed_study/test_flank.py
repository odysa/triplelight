"""Full partition checks of the flank algorithm, isolated from all bench data."""
from itertools import accumulate, product
from random import Random
import unittest

from flank import opening, replay
from flank_native import prices
from flank_verify import replay as check, verify


def partitions(lengths, a, b, cap):
    n = len(lengths)
    for mask in range(1 << (n - 1)):
        cuts = [0] + [k for k in range(1, n) if mask & (1 << (k - 1))] + [n]
        total = temporary = reserve = arena = 0
        for i, j in zip(cuts, cuts[1:]):
            if sum(lengths[i:j]) > cap:
                break
            labels = set()
            local = 0
            for t in range(i, j):
                labels.add(0 if t < a else 2 if t >= b else 1)
                if not a <= t < b:
                    local += lengths[t]
            views = len(labels) if len(labels) > 1 else 0
            total += views
            temporary = max(temporary, local)
            reserve = max(reserve, 16 * views)
            arena = max(arena, local + 16 * views)
        else:
            yield total, len(cuts) - 1, temporary + reserve, arena


class Flank(unittest.TestCase):
    def test_all_small_partitions(self):
        seen = set()
        for n in range(1, 5):
            for lengths in product((19, 59, 91), repeat=n):
                axis = tuple(accumulate(lengths, initial=0))
                caps = {v-u for u in axis for v in axis if v-u >= max(lengths)}
                for a in range(n):
                    for b in range(a+1, n+1):
                        window = (0, a, b, n)
                        for cap in caps:
                            legal = list(partitions(lengths, a, b, cap))
                            m = min(t[1] for t in legal)
                            for budget in range(m, m + 3):
                                desc, count, separate, arena = min(t for t in legal if t[1] <= budget)
                                arena = min(t[3] for t in legal if t[:2] == (desc, count))
                                p = opening(axis, window, cap, budget)
                                q = opening(axis, window, cap, budget, arena=True)
                                self.assertEqual(p[:3], (count, desc, separate))
                                self.assertEqual(q[:3], (count, desc, arena))
                                seen.add(desc)
                            result = replay(axis, (0, n), (a, b), cap)
                            check(axis, (0, n), (a, b), cap, result)
        self.assertEqual(seen, {0, 2, 3, 4})

    def test_larger_mixed_geometry_and_directed_tails(self):
        rng = Random(0xA0C)
        for _ in range(500):
            n = rng.randrange(5, 65)
            lengths = [rng.randrange(1, 300) for _ in range(n)]
            axis = tuple(accumulate(lengths, initial=0))
            a, b = sorted(rng.sample(range(n+1), 2))
            window = 0, a, b, n
            cap = rng.randrange(max(lengths), min(sum(lengths), 1800) + 1)
            m = opening(axis, window, cap).calls
            for budget in (m, m+1):
                p = opening(axis, window, cap, budget)
                q = opening(axis, window, cap, budget, arena=True)
                verify(axis, window, cap, budget, p, q)
                if min(lengths[a:b]) >= 48:
                    self.assertLessEqual(q.capacity, cap)
            i, j = sorted(rng.sample(range(n+1), 2))
            check(axis, (i, j), (a, b), cap, replay(axis, (i, j), (a, b), cap))

    def test_short_retained_piece_and_rescue(self):
        # An abstract one-row partial at a tight cap cannot cover a two-view table.
        axis = tuple(accumulate([795]*8 + [27], initial=0))
        window = (0, 8, 9, 9)
        self.assertEqual(opening(axis, window, 6387, arena=True)[:3], (1, 2, 6392))
        self.assertEqual(opening(axis, window, 6387, 2, arena=True)[:3], (2, 0, 6360))
        axis = (0, 123, 182, 241, 364)
        window = (0, 2, 3, 4)
        self.assertEqual(opening(axis, window, 123)[:3], (3, 2, 155))
        self.assertEqual(opening(axis, window, 123, arena=True)[:3], (3, 2, 123))

    def test_prior_price_search_with_extra_allowance_and_interior_clip(self):
        axis = (0, 200, 310, 357, 377, 396, 460, 552, 701, 890)
        for cap in (201, 263, 344, 706):
            for i, j in ((0, 9), (2, 9), (1, 7), (4, 6)):
                span = (i, 4, 6, j)
                m = opening(axis, span, cap).calls
                for budget in (m, m + 1, m + 2):
                    p = prices(axis, span, cap, budget)
                    self.assertLessEqual(p["arena"].calls, budget)
                    self.assertGreater(p["before"].trials, 0)

    def test_invalid_demand_and_budget(self):
        for span, cap, budget in [((1, 1, 1, 2), 70, 1), ((0, 1, 2, 2), 50, 0),
                                  ((0, 0, 2, 2), 70, 0)]:
            with self.assertRaises(ValueError):
                opening((0, 60, 70), span, cap, budget)
