"""Replay interrupted lookup, late conversion and both movement charges independently."""

from itertools import combinations, permutations
from random import Random
from unittest import TestCase

from . import role_activation_checks as checks
from .role_activation import EMPTY, Lazy, Paced, find_field, length
from .role_setup_checks import Audit


class Migration(TestCase):
    def test_every_pair_of_short_lists(self):
        for m in range(4):
            options = [4*i for i in range(1, m+1)]
            pool = [1, *options, 4*m+1] if m else [1]
            lists = [v for k in range(len(pool)+1) for v in combinations(pool, k)]
            for keys in permutations(options):
                for first in lists:
                    for second in lists:
                        trial = checks.Trace(keys, checks.Queue)
                        trial.open(1)
                        for x in (*first, None, *second):
                            trial.send(1, x)

    def test_queue_word(self):
        self.assertEqual(length(EMPTY), 0)
        self.assertEqual(length(0), 1)
        rng = Random(733)
        for size in range(1, 9):
            for _ in range(400):
                entries = sorted(rng.sample(range(128), size))
                bits = sum(j << (7*i) for i, j in enumerate(entries))
                self.assertEqual(length(bits), size)
                for j in range(128):
                    actual = find_field(bits, j)
                    expected = entries.index(j) if j in entries else -1
                    self.assertEqual(-1 if actual >= size else actual, expected)

    def test_eight_live_backups(self):
        a = checks.Trace(list(range(100, 356, 2)), cap=0)
        checks.activate(a)
        a.open(0)
        a.send(0, 101)
        self.assertEqual(a.result()["cache_peak"], 8)

    def test_migration_during_tail(self):
        for strategy in (Lazy, Paced):
            result = checks.stress(strategy)
            self.assertEqual((result["burst"], result["remapped_at_cut"], result["remapped_total"]),
                             (64, 0, 8128))
            post = checks.first_unseen(strategy)
            self.assertEqual((post["cold"], post["appends"], post["lookups"]), (1, 125, 125))

    def test_credit_guard(self):
        good = checks.comparison(checks.Queue, True)["all"]
        bad = checks.comparison(checks.Unfunded, True)["all"]
        self.assertEqual((good["combined"], bad["combined"], good["original_linear"]), (988, 1242, 290))
        self.assertGreater(bad["combined"], 4*bad["original_linear"])
        self.assertLess(good["combined"], 4*good["original_linear"])

    def test_delayed_alias_and_termination(self):
        keys = [900, 100, 200, 400, 500, 300]
        a = checks.Trace(keys)
        a.open(0)
        a.send(0, 900)
        checks.activate(a)
        self.assertFalse(a.model.cursors[0].ordered)
        self.assertFalse(a.model.visible(0, 0, 930))
        a.send(0, 940, False)
        self.assertTrue(a.model.visible(0, 0, 930))
        self.assertFalse(a.model.cursors[0].ordered)
        a.send(0, None)
        self.assertTrue(a.model.visible(0, 0, 990))
        a.send(0, 200)
        self.assertTrue(a.model.cursors[0].ordered)
        self.assertTrue(a.model.visible(0, 0, 990))
        self.assertTrue(a.model.visible(0, 2, 200))

    def test_alternate_and_retire(self):
        rng = Random(5109)
        for m in (2, 5, 9, 16, 32, 64, 65, 127, 128):
            for cap in (0, 1, 9):
                order = [20*i+100 for i in range(m)]
                rng.shuffle(order)
                eager = Audit(order, cap=cap)
                lazy = checks.Trace(order, Lazy, cap)
                priced = checks.Trace(order, Paced, cap)
                queue = checks.Trace(order, checks.Queue, cap)
                experiments = (eager, lazy, priced, queue)
                current = {}
                for i in range(20):
                    for a in experiments:
                        a.open(i)
                    current[i] = 0
                for _ in range(400):
                    i = rng.choice(list(current))
                    current[i] += rng.randrange(1, 19)
                    val = 100+10*current[i]
                    alias = bool(rng.randrange(2))
                    end = current[i] >= m or not rng.randrange(4)
                    for a in experiments:
                        a.send(i, val)
                        if alias:
                            a.send(i, val+3, False)
                        if end:
                            a.send(i, None)
                    if end:
                        current[i] = 0
                    for k in ("linear", "finger", "issued", "setup", "setup_writes"):
                        self.assertEqual(eager.model.fees[k], lazy.model.fees[k])
                    if len(current) > 2 and not rng.randrange(16):
                        for a in experiments:
                            a.close(i)
                        del current[i]
