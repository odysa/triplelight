"""Check dynamic rank accounting, order sensitivity and incomplete coverage."""
from collections import Counter
from random import Random
import unittest

from .rank_checks import _compare, profile
from .rank_order import _adjust, _below, Ordinals, Runs
from .rank_shapes import hubs
from .ranked import evaluate, Ranked


class RankOrder(unittest.TestCase):
    def test_avl_rank_counts_and_deletions(self):
        rng = Random(401)
        counts = Counter()
        root = None

        def validate(node, low, high):
            if node is None:
                return 0, 0
            self.assertLess(low, node.rank)
            self.assertLess(node.rank, high)
            self.assertEqual(node.count, counts[node.rank])
            self.assertGreater(node.count, 0)
            a, x = validate(node.child[0], low, node.rank)
            b, y = validate(node.child[1], node.rank, high)
            self.assertLessEqual(abs(a - b), 1)
            self.assertEqual(node.height, 1 + max(a, b))
            self.assertEqual(node.total, x + y + node.count)
            return node.height, node.total

        def update(v, delta):
            nonlocal root
            counts[v] += delta
            root = _adjust(root, v, delta)
            self.assertEqual(validate(root, -1, 100)[1], sum(counts.values()))
            self.assertEqual(_below(root, v), sum(counts[i] for i in range(v)))

        for v in range(100):
            update(v, 1)
        for _ in range(1500):
            v = rng.randrange(100)
            update(v, -1 if counts[v] and rng.randrange(2) else 1)
        for v in rng.sample(range(100), 100):
            while counts[v]:
                update(v, -1)
        self.assertIsNone(root)

    def test_sparse_histograms_against_linear_scan(self):
        rng = Random(428)
        for n in (1, 7, 8, 19, 64, 67):
            rank = [0] * n
            labels = [set() for _ in rank]
            order = Ordinals(n, Ranked())
            for _ in range(256):
                j = rng.randrange(n)
                label = rng.randrange(6)
                if rank[j] is not None:
                    if not rng.randrange(2) and label not in labels[j]:
                        labels[j].add(label)
                        order.block(j, label, rank[j])
                    else:
                        score = rng.randrange(1, 19) if rng.randrange(20) else None
                        order.transfer(j, rank[j], score, labels[j])
                        rank[j] = score
                hidden = set(rng.sample(range(1, 19), rng.randrange(19)))
                runs = Runs()
                for score in rng.sample(sorted(hidden), len(hidden)):
                    runs.add(score)
                start = rng.randrange(n + 1)
                clear = next((i for i in range(start, n) if rank[i] is not None
                              and label not in labels[i] and rank[i] not in hidden), n)
                self.assertEqual(order.successor(start, label, runs.intervals()), clear)

    def test_skip_without_prefix_or_dense_guard(self):
        for name, width in (("trap", 1), ("alternating", 2)):
            row = profile(17, name, 4, 0, (False,), ("dense", "full"))["trials"]["row"]
            self.assertLess(row["full"]["explicit"], row["dense"]["explicit"])
            self.assertEqual(row["full"]["width"], width)
            self.assertEqual(row["full"]["dense_slots"], 0)

    def test_nearly_universal_hub_survives_dilution(self):
        row = profile(17, "dilute", 3, 1, (True,), ("universal", "dense"))["trials"]["column"]
        self.assertEqual(row["universal"]["universal_skips"], 0)
        self.assertGreater(row["dense"]["locks"], 0)
        self.assertLess(row["dense"]["explicit"], row["universal"]["explicit"])

    def test_witnesses_preserve_order_and_budget(self):
        (graph, left, right), _ = hubs(8, 3, name="dilute", holes=2)
        _compare(graph, [s for s, _ in left], [t for t, _ in right], True, False)
        (s, _), *rest = left
        trial = evaluate(graph, [(s, 1 << 63), *rest], right, guard="dense")
        self.assertEqual((trial.failure, trial.count), ("overflow", None))
        trial = evaluate(graph, left, right, guard="dense", budget=17)
        self.assertEqual((trial.failure, trial.count, trial.events), ("budget", None, 17))
