"""Replay the cap decision and check the worst-case dictionary envelope."""

import json
from pathlib import Path
from unittest import TestCase

from scale_budget import GIB, ceiling, dictionary, preflight, vector

OUT = Path(__file__).with_name("results") / "scale-a59"


class BudgetTests(TestCase):
    def test_frozen_cap(self):
        for n, name, status in [
            (100_000_000, "admit", "eligible"),
            (1_253_567_798, "refuse", "raw-input-exceeds-address-space")
        ]:
            budget = preflight(n, 92_498_623, 8604, 1792, 24*GIB)
            self.assertEqual(budget["status"], status)
            self.assertEqual(budget, json.loads((OUT / f"{name}.json").read_text()))

    def test_dense_and_wide_dictionary_bounds(self):
        for bound in [1, 15, 16, 65537, 100_000_000, 1_253_567_798]:
            cap = dictionary(bound)
            choices = {bound}
            for i in range(1, bound.bit_length()+1):
                choices.update([min(bound, 1 << i), min(bound, (1 << i)-1)])
            for size in choices:
                self.assertLessEqual(min(8*size+16, 136), cap)
                if size < 16:
                    continue
                high = (1 << 64)-1
                b = (high//size).bit_length()
                sparse = vector(size+(high >> b))+8*ceiling(b*size, 64)+40
                self.assertLessEqual(min(sparse, 8*size+16), cap)
                self.assertLessEqual(vector(4*size-1)+32, cap)

    def test_routing_limits(self):
        base = (100_000_000, 92_498_623, 8604)
        for grant, cap, reason in [
            (1792, 1, "raw-input-exceeds-address-space"),
            (1792, 3, "build-envelope-exceeds-address-space"),
            (16384, 12, "query-envelope-exceeds-address-space"),
            (64, 24, "insufficient-complete-sweep-grant"),
        ]:
            self.assertEqual(preflight(*base, grant, cap*GIB)["status"], reason)
        for n, s, p in [(0, 0, 0), (1, 2, 1), (70000, 1000, 65537), (1 << 32, 1, 1)]:
            with self.assertRaises(ValueError):
                preflight(n, s, p, 1792, 24*GIB)
