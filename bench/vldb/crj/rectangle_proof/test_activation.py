"""Check monotone deletion, first-label barriers and private meeting promotion."""
from random import Random
import unittest

from .activation import Activated, _Layer, evaluate
from .activation_checks import compare, profile, MODES
from .activation_shapes import barrier, private
from .retirement import evaluate as retire
from .walks import Snapshot


class Activation(unittest.TestCase):
    def test_successor_against_sparse_exhaustive_scan(self):
        rng = Random(2061)
        n = 129
        stats = Activated()
        layer = _Layer(n, stats)
        removed = set()
        hidden = {a: set() for a in range(5)}
        for _ in range(4096):
            j, a = rng.randrange(n), rng.randrange(5)
            if rng.randrange(48) == 0:
                layer.erase(j)
                removed.add(j)
            else:
                layer.mark(a, j)
                hidden[a].add(j)
            start = rng.randrange(n + 1)
            expected = next((i for i in range(start, n) if i not in removed and i not in hidden[a]), n)
            self.assertEqual(layer.successor(a, start), expected)
        self.assertLessEqual(stats.rewrites, n * n.bit_length())

    def test_activations_behind_an_unresolved_first_column(self):
        n = 16
        trial = profile("barrier", n, MODES)["trials"]
        self.assertEqual(trial["membership"]["explicit"], 2 * n - 1)
        self.assertEqual(trial["membership"]["scanned"], n * n)
        self.assertEqual(trial["sparse"]["scanned"], 2 * n - 1)
        self.assertEqual(trial["sparse"]["local_pairs"], n - 1)

    def test_promoted_witness_skips_quadratic_tail(self):
        records = profile("private", 32, MODES)["trials"]
        self.assertEqual(records["pivot"]["explicit"], 121)
        self.assertEqual(records["sparse"]["explicit"], 1024)
        self.assertEqual(records["pivot"]["cached_deep"], 0)
        records = profile("split", 32, MODES)["trials"]
        self.assertLess(records["two"]["explicit"], records["pivot"]["explicit"])
        self.assertLessEqual(records["two"]["cached_deep"], 2)

    def test_preclosed_column_never_contributes_twice(self):
        graph = Snapshot(range(8), [(4, 1), (1, 2)])
        original, runs = compare(graph, tuple(range(3, 8)), (2,), True, False)
        self.assertEqual(original.count, 4)
        self.assertEqual(runs["pivot"].preclosed, 1)
        self.assertEqual(runs["pivot"].explicit, 0)

    def test_budget_failures_preserve_delivery_prefix(self):
        args = private(5)
        for budget in range(46):
            before, after = [], []
            x = retire(*args, trace=before, budget=budget)
            y = evaluate(*args, trace=after, budget=budget, pivots=2)
            self.assertEqual((x.count, x.failure), (y.count, y.failure))
            self.assertEqual(before, after)

    def test_wrong_orientation_has_no_live_roster(self):
        graph, left, right = barrier(4)
        with self.assertRaises(ValueError):
            evaluate(graph, left[:1], right, transpose=False)

    def test_checked_output_after_conditional_skips(self):
        graph, left, right = barrier(4)
        left[0] = left[0][0], 1 << 63
        trial = evaluate(graph, left, right, pivots=1)
        self.assertEqual((trial.count, trial.failure), (None, "overflow"))
