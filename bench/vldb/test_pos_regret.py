"""Exact small games. Enumerate layouts and hot sets independently of the solver."""
from itertools import combinations, combinations_with_replacement, product
import unittest

from pos_regret import Action, Scenarios, allocate
from pos_regret_audit import capacity_dp, certify, optimize, reprice, sweep


def frame(local, borrowed, merged, sliced):
    return (Action("inline", local, local, 0), Action("merged", borrowed, merged, 1),
            Action("slice", borrowed, sliced, 2))


def scenarios(n, hot):
    return [frozenset(h) for k in range(hot + 1) for h in combinations(range(n), k)]


def cost(plan, shock, burst):
    return sum(a.stored + (1 + burst * (i in shock)) * a.requested for i, a in enumerate(plan))


def brute(model):
    shocks = scenarios(len(model.menus), model.hot)
    plans = [p for p in product(*model.menus) if sum(a.calls for a in p) <= model.cap]
    table = {p: [cost(p, h, model.burst) for h in shocks] for p in plans}
    optimum = [min(row) for row in zip(*table.values(), strict=True)]
    regrets = {p: max(v - best for v, best in zip(row, optimum, strict=True)) for p, row in table.items()}
    return shocks, table, optimum, regrets


class CheckRegret(unittest.TestCase):
    def test_split_loss_is_necessary(self):
        model = Scenarios([frame(5, 1, 9, 3)], cap=1, hot=0, burst=0)
        toll = model.toll()
        self.assertEqual((toll.price_2, toll.base_2, toll.error_2), (6, 14, 6))
        self.assertEqual(model.optimum(set())[0], 10)

    def test_the_priced_plan_can_miss_the_integer_optimum(self):
        model = Scenarios([frame(3, 1, 5, 3), frame(5, 1, 9, 3), frame(5, 2, 6, 5)], 3, 1, 3)
        _, _, _, regrets = brute(model)
        toll = model.toll()
        solution, _ = model.minimize(toll.increments_2)
        self.assertEqual((regrets[tuple(solution)], min(regrets.values())), (2, 1))
        self.assertEqual(toll.error_2, 4)

    def test_slots_against_all_integral_assignments(self):
        # Every gain pair in [0,3]^2, including ties, zeros and increasing
        # pairs. A negative common intercept checks signed interval costs.
        for pairs in combinations_with_replacement(product(range(4), repeat=2), 3):
            menus = [tuple(Action(str(k), 0, 0, k) for k in range(3)) for _ in pairs]
            values = [[-5, -5 - x, -5 - x - y] for x, y in pairs]
            for k in range(7):
                v, plan = allocate(menus, k, lambda i, a: values[i][a.calls])
                best = min(sum(values[i][slot] for i, slot in enumerate(s))
                           for s in product(range(3), repeat=3) if sum(s) <= k)
                self.assertEqual(v, best)
                self.assertLessEqual(sum(a.calls for a in plan), k)

    def test_regret_and_every_price_certificate(self):
        shapes = [frame(3, 1, 5, 3), frame(5, 1, 9, 3), frame(5, 2, 6, 5),
                  frame(8, 2, 5, 4), frame(4, 3, 4, 4)[:2], frame(3, 2, 7, 4)[:1]]
        for menus in combinations_with_replacement(shapes, 3):
            for k, g in product(range(7), range(4)):
                model = Scenarios(menus, k, g, 3)
                shocks, table, optima, regrets = brute(model)
                self.assertEqual([model.optimum(s)[0] for s in shocks], optima)
                for price in {model.price, 0, 5}:
                    toll = model.toll(price)
                    # Minimize over *all* assignments with a Lagrange toll.
                    # Here even the infeasible ones are in the product.
                    reference = [min(2 * cost(p, h, 3) + price * (sum(a.calls for a in p) - k)
                                     for p in product(*menus)) for h in shocks]
                    for optimum, dual in zip(optima, reference, strict=True):
                        self.assertTrue(0 <= 2 * optimum - dual <= toll.error_2)
                    upper = {p: max(2 * c - d for c, d in zip(row, reference, strict=True))
                             for p, row in table.items()}
                    answer, audit = model.minimize(toll.increments_2)
                    self.assertEqual(audit["score_2"] - toll.base_2, min(upper.values()))
                    self.assertEqual(upper[tuple(answer)], min(upper.values()))
                    priced = reprice(menus, price, 3, "priced")
                    alternate, trace = optimize(menus, priced, k, g)
                    self.assertEqual(trace["score_2"], audit["score_2"])
                    self.assertEqual(upper[tuple(alternate)], min(upper.values()))
                    self.assertLessEqual(2 * (regrets[tuple(answer)] - min(regrets.values())), toll.error_2)
                    result = model.assess(answer, toll)
                    self.assertTrue(result["lower"] <= regrets[tuple(answer)] <= result["upper"])
                    if k in (0, 6) and price == model.price:
                        self.assertEqual(toll.error_2, 0)

    def test_independent_envelopes_and_integral_rejection(self):
        menus = [[(8, 9, 0), (6, 14, 1), (3, 27, 2)], [(2, 3, 0), (1, 3, 1), (3, 0, 2)]]
        grid = range(32)
        for cap, price in product(range(5), range(8)):
            for t, low in sweep(menus, cap, 1, price, grid):
                dual = 2 * t - cap * price + sum(
                    min(2 * (base + max(0, risk - t)) + price * c for base, risk, c in menu)
                    for menu in menus)
                self.assertEqual(low, dual)
                self.assertLessEqual(low, 2 * capacity_dp(menus, t, cap, 1))
        optimum = min(capacity_dp(menus, t, 2, 1) for t in grid)
        certify(menus, 2, 1, optimum, 9)
        with self.assertRaisesRegex(ValueError, "suboptimal"):
            certify(menus, 2, 1, optimum + 1, 9)

    def test_bad_inputs(self):
        good = [frame(5, 2, 6, 5)]
        for bad in ([], [[]], [good[0][1:]], [[Action("x", 1, 0, 0)]],
                    [good[0] + (Action("x", 1, 2, 3),)]):
            with self.assertRaises(ValueError):
                Scenarios(bad, 1, 1, 1)
        for params in [(3, 1, 1), (1, 2, 1), (1, 1, -1), (1, True, 1)]:
            with self.assertRaises(ValueError):
                Scenarios(good, *params)
        model = Scenarios(good, 1, 1, 1)
        with self.assertRaises(ValueError):
            model.assess([good[0][-1]], model.toll())


if __name__ == "__main__":
    unittest.main()
