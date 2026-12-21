"""Structural counterexamples, exact offline checks and hard-cap transitions."""
from fractions import Fraction
from itertools import combinations, product
import json
from pathlib import Path
import random
import unittest

from ..oracle.cut import Certificate, FREE
from . import heights
from .height_checks import audit
from .offline import calendar, dynamic


class Thresholds(unittest.TestCase):
    def test_power_and_capacity_rounding(self):
        for k, h in [(1, 1), (2, 3), (4, 0), (None, 2), (4, True), (4.0, 2)]:
            with self.assertRaises(ValueError):
                heights.Budget(k, h)
        for h in range(1, 80):
            for k in range(h + 1, 3 * h + 3):
                cap = heights.Budget(k, h)
                m = cap.width
                self.assertLess(cap.mass, m * (k + 1))
                self.assertGreaterEqual(h * (m + 1), (m - 1) * (k + 1))
                self.assertGreater(cap.shrink, h)
                self.assertLessEqual(cap.factor, (2 + Fraction(2 * k, h + 1)) * m * (m + 2))
        self.assertEqual(heights.Budget(5, 4).factor, Fraction(245, 4))

    def test_speculation_is_discarded_at_a_proven_obstruction(self):
        # The free answer and the first Boolean must both disappear.
        def test(s, t, x, y):
            if s == 0:
                return True
            return False if x + y >= s else None

        for h in (1, 2, 4):
            k = h + 1
            out, stats = heights.serve([(0, 0), (1, 1), (k + 1, 0)], k, h, test, lambda *_: None)
            self.assertIsNone(out)
            self.assertEqual(stats.served, 2)
            self.assertTrue(stats.refused)
            self.assertGreaterEqual(stats.repairs, heights.Budget(k, h).retry_limit)
            audit(heights.Budget(k, h), stats, None)

    def test_unseen_orders_and_both_sweep_directions(self):
        rng = random.Random(73413)
        for h, k in ((1, 2), (2, 3), (3, 4), (3, 5), (2, 7)):
            for _ in range(16):
                cells = list(product(range(2), repeat=2))
                rows = [rng.choice(cells) for _ in range(11)]
                certs = {}
                for pair in set(rows):
                    a, b = rng.randint(1, 4), rng.randint(1, 4)
                    x = rng.randint(0, h)
                    certs[pair] = Certificate.witnesses(a, b, [(x, h - x)])
                certs[rows[0]] = FREE
                live, purchases = {}, 0

                def resize(side, root, n):
                    nonlocal purchases
                    before = live.get((side, root), 0)
                    if n > before:
                        purchases += n - before
                    live[side, root] = n
                    self.assertLessEqual(sum(live.values()), k)

                def test(s, t, x, y):
                    self.assertEqual(x, live.get((0, s), 0))
                    self.assertEqual(y, live.get((1, t), 0))
                    return s == t if certs[s, t].decided(x, y) else None

                out, stats = heights.serve(rows, k, h, test, resize)
                cost = dynamic(rows, certs, h)
                self.assertEqual(cost, calendar(rows, certs, h))
                self.assertEqual(out, [s == t for s, t in rows])
                self.assertEqual(stats.events, purchases)
                audit(heights.Budget(k, h), stats, cost)

    def test_uniform_offline_paging_witness(self):
        for k in range(2, 9):
            pages = set(range(k + 1))
            for h in range(1, k + 1):
                initial = {frozenset([0, *others]) for others in combinations(pages - {0}, h - 1)}
                expected = {frozenset([1, *others]) for others in combinations(pages - {1}, h - 1)}
                after = {s if 1 in s else s - {0} | {1} for s in initial}
                self.assertEqual(after, expected)
                self.assertEqual(len(initial), len(after))
                misses = sum(1 not in s for s in initial)
                self.assertEqual(Fraction(misses, len(initial)), Fraction(k - h + 1, k))

    def test_paper_rows(self):
        source = Path(__file__).resolve().parents[4]
        data = source / "bench/results/crj-eviction/heights/checks.json"
        paper = (source / "docs/crj-heights.md").read_text()
        for pair, row in json.loads(data.read_bytes())["comparisons"]["graph"].items():
            fields = [pair, *(f"{row[k]:,}" for k in ("compared", "optimum", "paid", "near"))]
            fields.append(f"{row['wins']:,} / {row['losses']:,}")
            ratio = Fraction(row["worst"])
            fields.append(f"{float(ratio):g}" if 10 % ratio.denominator == 0 else str(ratio))
            fields.extend(f"{row[k]:,}" for k in ("refused", "abandoned"))
            self.assertEqual(paper.count("| " + " | ".join(fields) + " |"), 1)
