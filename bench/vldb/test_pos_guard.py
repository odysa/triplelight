"""Exhaust price breakpoints and the unrestricted constrained optimum on tiny menus."""

from itertools import combinations, product
import random
import unittest

if __package__:
    from .pos_guard import MAX_PRICE, Action, Oracle, Totals, guarded, local_guard, total
else:
    from pos_guard import MAX_PRICE, Action, Oracle, Totals, guarded, local_guard, total


def breakpoints(outcomes, rate):
    # Between crossings of any two distinct slopes the ordering is fixed.
    prices = {0, rate, MAX_PRICE}
    for x, y in combinations(outcomes, 2):
        if x.read != y.read:
            crossing = (1000 * (x.stored - y.stored)) // (y.read - x.read)
            prices.update(i for i in range(crossing - 1, crossing + 2) if 0 <= i <= MAX_PRICE)
    return sorted(prices)


class GuardTests(unittest.TestCase):
    def test_unsupported_solution_requires_fallback(self):
        base = Action("prefix", 6, 6, 1)
        menu = [base, Action("inline", 7, 0, 0), Action("first", 4, 9, 1), Action("last", 5, 7, 1)]
        # At lambda=500 the minimizer switches directly between (4,13)
        # and (7,7). Both violate the componentwise limit (6,12).
        price, plan, bound, _ = guarded(
            1000, total([base]), lambda p, k: total(Oracle([menu], p).plan(k)))
        self.assertIsNone(price)
        self.assertEqual(plan, Totals(6, 12, 1))
        local = total(local_guard([base], [menu], 1000))
        self.assertEqual(local, Totals(5, 12, 1))
        self.assertLessEqual(bound, local.score(1000))

    def test_each_cap_against_complete_actions_and_price_breakpoints(self):
        rng = random.Random(9561)
        for _ in range(36):
            menus = []
            for _ in range(rng.randrange(1, 4)):
                menus.append([Action(kind, rng.randrange(1, 12), rng.randrange(1, 15) if k else 0, k)
                              for kind, k in (("inline", 0), ("whole", 1), ("slice", 2), ("last", 1))])
            # The original cap can exceed the number of calls actually used.
            rate = rng.choice((0, 1, 250, 1000, 6000, MAX_PRICE))
            original = Oracle([m[:-1] for m in menus], rate)
            for cap in range(2 * len(menus) + 1):
                base = total(original.plan(cap))
                outcomes = {total(x) for x in product(*menus) if total(x).calls <= base.calls}
                exact = min(x.score(rate) for x in outcomes if x.fits(base))

                def solve(p, k):
                    result = total(Oracle(menus, p).plan(k))
                    self.assertEqual(result.score(p), min(v.score(p) for v in outcomes))
                    return result

                _, chosen, bound, _ = guarded(rate, base, solve)
                self.assertTrue(chosen.fits(base))
                self.assertLessEqual(bound, exact)
                self.assertLessEqual(exact, chosen.score(rate))
                supported = [base.score(rate)]
                previous = None
                for price in breakpoints(outcomes, rate):
                    value = solve(price, base.calls)
                    if previous:
                        self.assertGreaterEqual(value.stored, previous.stored)
                        self.assertLessEqual(value.read, previous.read)
                    if value.fits(base):
                        supported.append(value.score(rate))
                    previous = value
                self.assertEqual(chosen.score(rate), min(supported))
