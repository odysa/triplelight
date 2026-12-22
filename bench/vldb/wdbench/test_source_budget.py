"""Brute checks for capped reads and source grant intervals."""
from itertools import accumulate, product
import json
from pathlib import Path
import unittest

from prepare import digest
from source_budget import COMPETING, CONTROL, EVIDENCE, FLOORS, FRAME, NET_POOL, Cost, Scenario, calls, compare


class ReadBudget(unittest.TestCase):
    def test_greedy_and_extension_bounds(self):
        verified = 0
        for n in range(1, 7):
            for lengths in product((1, 2, 5), repeat=n):
                offsets = list(accumulate(lengths, initial=0))
                prior = n
                for cap in range(max(lengths), 10):
                    # Every legal earlier split, independent of greedy grouping.
                    dp = [0]
                    for i in range(1, n+1):
                        dp.append(1+min(dp[j] for j in range(i) if offsets[i]-offsets[j] <= cap))
                    full = calls(offsets, (0, n), cap)
                    self.assertEqual(full, dp[-1])
                    self.assertLessEqual(full, prior)
                    if n >= 2:
                        self.assertLessEqual(calls(offsets, (1, n-1), cap), full)
                    prior = full
                    verified += 1
        self.assertGreater(verified, 5000)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            calls([0, 12], (0, 1), 11)

    def test_every_possible_clip_and_fixed_price(self):
        positions = list(accumulate([1673, 3022, 5198, 2513, 577, 4013], initial=0))
        lo, hi = Cost(300_000, 17000), Cost(302_000, 20000)
        p = Scenario(True, 0, (1, 5), (0, 6), lo, hi)

        def count(span, cap):
            return calls(positions, span, cap)

        for free in range(305000, 323000, 250):
            for floor in (FRAME, 8192, 16384, CONTROL):
                state, bounds = compare(p, floor, free, count)
                outcomes = set()
                for fixed, adjustable in product(range(300000, 302001, 500), (17000, 18000, 20000)):
                    funded = min(adjustable, free-fixed)
                    accepted = funded >= min(adjustable, floor)
                    outcomes.add(accepted)
                    if not accepted or not bounds:
                        continue
                    for span in product((0, 1), (5, 6)):
                        extra = count(span, funded) - count(span, adjustable)
                        self.assertTrue(bounds[0] <= extra <= bounds[1])
                expected = {False} if state == "decline" else {True, False} if state == "uncertain" else {True}
                self.assertEqual(outcomes, expected)

    def test_frozen_scope_and_pressure(self):
        root = Path(__file__).resolve().parents[2] / "results/vldb-packed-source-fences"
        data = (root / "budget.json").read_bytes()
        self.assertEqual(digest(data), "9251cb0f49f695153a41772fd59a892ca5f37a85e26f4bc1fc14fc4da6912d29")
        report = json.loads(data)
        self.assertEqual(report["basis"], digest((root / "eligibility.json").read_bytes()))
        self.assertEqual((report["budget"], report["basis"]), (NET_POOL, EVIDENCE))
        for scope, original, extra in (
            ("subsets", 119, [2, 18, 39, 112, 478]),
            ("whole", 65, [2, 12, 29, 80, 328]),
        ):
            data = report[scope]
            self.assertEqual(data["max_workspace"], 610304)
            cells = {(r["competing"], r["floor"]): r for r in data["cells"]}
            self.assertEqual(set(cells), set(product(COMPETING, FLOORS)))
            for debit in COMPETING:
                for floor in FLOORS:
                    row = cells[debit, floor]
                    self.assertEqual(sum(row["states"].values()), data["cases"])
                    self.assertLessEqual(row["granted_bytes"][0], row["granted_bytes"][1])
                    self.assertLessEqual(row["granted_bytes"][1], data["cases"]*(NET_POOL-debit))
                self.assertEqual(cells[debit, None]["states"], cells[debit, CONTROL]["states"])
            for debit, penalty in zip(COMPETING[:-1], extra, strict=True):
                self.assertEqual(cells[debit, None]["states"]["decline"], original)
                self.assertEqual(cells[debit, FRAME]["states"]["trimmed"], original)
                self.assertEqual(cells[debit, FRAME]["extra_calls"], [penalty, penalty])
            self.assertGreater(cells[COMPETING[-1], FRAME]["states"]["uncertain"], 0)
