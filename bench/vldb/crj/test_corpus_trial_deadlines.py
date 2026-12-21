"""Compare strict interval sweeps with every integer deadline and launch allocation."""
from itertools import product
import unittest

from corpus_trial_deadlines import intervals, strict_intervals


def brute(left, right, budget, horizon):
    # A missing time represents an answerless request, which always costs H.
    def wait(arm, jumps, h):
        return sum(min(h, t+j) if t else h for t, j in zip(arm, jumps))
    earned = {"treatment": set(), "control": set()}
    for h in range(1, horizon+1):
        delta = []
        for p, q, r in product(range(budget+1), repeat=3):
            if p+q+r <= budget:
                delta.append(wait(right, [p, q], h) - wait(left, [r, 0], h))
        if min(delta) > 0:
            earned["control"].add(h)
        elif max(delta) < 0:
            earned["treatment"].add(h)
    return earned


class Deadlines(unittest.TestCase):
    def test_every_budget_allocation_and_deadline(self):
        values = [None, 1, 3, 5]
        for a, b, c, d in product(values, repeat=4):
            walls = [[x for x in arm if x] for arm in ((a, b), (c, d))]
            exposed = [[a] if a else [], walls[1]]
            for budget in range(5):
                expected = brute([a, b], [c, d], budget, 6)
                result = strict_intervals(walls, exposed, budget, 6)
                for arm, runs in result.items():
                    self.assertTrue(all(1 <= x <= y <= 6 for x, y in runs))
                    self.assertTrue(all(prev[1]+1 < nxt[0] for prev, nxt in zip(runs, runs[1:])))
                    self.assertEqual({h for x, y in runs for h in range(x, y+1)}, expected[arm])

    def test_large_crossing_is_not_rounded_to_a_tie(self):
        disjoint = 1 << 56
        # The crossover happens at disjoint + 1/3.
        result = intervals([disjoint, disjoint+4], {disjoint: -1, disjoint+4: 11})
        self.assertEqual(result, [[disjoint, disjoint]])
        result = intervals([disjoint, disjoint+4], {disjoint: 1, disjoint+4: -11})
        self.assertEqual(result, [[disjoint+1, disjoint+4]])

    def test_single_deadline_ties_and_empty_calls(self):
        empty = {"control": [], "treatment": []}
        self.assertEqual(strict_intervals([[], [1]], [[], []], 0, 1), empty)
        self.assertEqual(strict_intervals([[], []], [[], []], 40, 60), empty)
        self.assertEqual(strict_intervals([[], [1]], [[], [1]], 1, 3)["treatment"], [[3, 3]])
        with self.assertRaisesRegex(ValueError, "invalid deadline"):
            strict_intervals([[], []], [[], []], -1, 3)


if __name__ == "__main__":
    unittest.main()
