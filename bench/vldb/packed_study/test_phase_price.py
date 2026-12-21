"""Compare phase prices with every contiguous split, including every short cap."""
from itertools import accumulate, combinations, pairwise, product
import unittest

from phase_price import Geometry


def subset(n, mask):
    return [i for i in range(n) if mask >> i & 1]


def brute(offset, selected, cap, c):
    if not selected:
        return 0
    best = None
    for bits in range(1 << (len(selected) - 1)):
        cuts = [0] + [1 + i for i in subset(len(selected) - 1, bits)] + [len(selected)]
        spans = [offset[selected[j - 1] + 1] - offset[selected[i]] for i, j in pairwise(cuts)]
        if max(spans) <= cap:
            cost = sum(spans) + len(spans) * c
            best = cost if best is None else min(best, cost)
    return best


def cost(geom, selected, phase):
    end = 0
    amount = 0
    requested = set(geom.points(selected))
    for a, b in geom.plan(selected, phase):
        if a < end or not 0 < b - a <= geom.cap:
            raise ValueError("unusable plan")
        end = b
        amount += geom.call + b - a
        requested = {(i, j) for i, j in requested if not a <= i < j <= b}
    if requested:
        raise ValueError("omitted rank")
    return amount


def check(widths, cap, c):
    g = Geometry(widths, cap, max(widths), c)
    period = g.period
    n = len(widths)
    prices = {}
    weights = []
    costs = [0] * period
    for mask in range(1 << n):
        chosen = subset(n, mask)
        optimal = brute(g.offset, chosen, cap, c)
        attempts = [cost(g, chosen, phase) for phase in range(period)]
        mean = g.scaled_mean(chosen)
        factor = period * (cap + c)
        if (min(attempts) < optimal or mean != sum(attempts) or
                mean * (cap + c) > optimal * (factor + c * (cap - 1))):
            raise ValueError(("mean bound", widths, cap, c, chosen))
        phase, actual = g.choose([(1, chosen)])
        if (phase, actual) != (attempts.index(min(attempts)), min(attempts)):
            raise ValueError("phase sweep")
        prices[mask] = mean, optimal
        weight = (mask * 13) % 7
        weights.append((weight, chosen))
        for phase, price in enumerate(attempts):
            costs[phase] += weight * price
    if g.choose(weights) != (costs.index(min(costs)), min(costs)):
        raise ValueError("weighted phase sweep")
    for mask, (mean, optimal) in prices.items():
        missing = subset(n, ~mask)
        for i in missing:
            larger, required = prices[mask | (1 << i)]
            if larger < mean or not max(0, widths[i] - c) <= required - optimal <= widths[i] + c:
                raise ValueError("marginal bound")
        for i, j in combinations(missing, 2):
            if (prices[mask | (1 << i)][0] + prices[mask | (1 << j)][0]
                    < mean + prices[mask | (1 << i) | (1 << j)][0]):
                raise ValueError("submodularity")
    return len(prices)


class PhaseCosts(unittest.TestCase):
    def test_exhaustive(self):
        count = 0
        for n in range(1, 5):
            for widths in product((1, 2, 4), repeat=n):
                for cap in range(max(widths), sum(widths) + 1):
                    for c in (0, 1, 3, 7):
                        count += check(widths, cap, c)
        self.assertGreater(count, 30_000)

    def test_sharp_ratio_with_outside_maximum(self):
        for cap in range(1, 21):
            for largest in range(1, cap + 1):
                for c in (0, 1, 19):
                    g = Geometry([1] * cap + [largest], cap, largest, c)
                    self.assertEqual(g.scaled_mean(range(cap)), g.period * (cap + c) + c * (cap - 1))

    def test_largest_diminishing_returns_violation(self):
        for w in range(1, 16):
            for c in (0, 1, 3, 7, 16):
                cap = w + 2
                starts = list(accumulate((w + 1, 1, w, 1, w + 1), initial=0))

                def marginal(xs):
                    return brute(starts, sorted(xs + [2]), cap, c) - brute(starts, xs, cap, c)

                self.assertEqual(marginal([0, 1, 3, 4]) - marginal([1, 3]), c + min(w, c))

    def test_rejections(self):
        g = Geometry([1, 3], 4, 3, 9)
        for invalid in ([0, 0], [1, 0], [2], [-1], [False]):
            with self.assertRaises(ValueError):
                g.scaled_mean(invalid)
        for widths in ([0], [4], [1.0]):
            with self.assertRaises(ValueError):
                Geometry(widths, 4, 3, 0)
        with self.assertRaises(ValueError):
            g.choose([(-1, [0])])
        with self.assertRaises(ValueError):
            list(g.plan([1], 2))


if __name__ == "__main__":
    unittest.main()
