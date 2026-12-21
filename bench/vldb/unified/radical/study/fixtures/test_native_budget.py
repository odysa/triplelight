"""Bound, growth and decision checks for the paired native reader."""

import itertools
import json
import tempfile
import unittest
from pathlib import Path

import native_budget as b

ROOT = Path(__file__).resolve().parent / "../../results/spans/routing"


def control():
    record = json.loads((ROOT / "large.jsonl").read_text().splitlines()[1])
    return record["census"] | record["construction"]


class NativeBudget(unittest.TestCase):
    def test_balance_and_binary_search(self):
        for s in range(1, 5):
            least = {}
            for degrees in itertools.product(range(8), repeat=s):
                h = sum(degrees)
                area = sum(sum(range(1, m + 1)) for m in degrees)
                least[h] = min(area, least.get(h, area))
            for h in range(8):
                self.assertEqual(least[h], b.minimum_area(h, s))
            for n in range(s, 8):
                self.assertEqual(
                    b.head_ceiling(n, s), max(h for h in least if least[h] <= n)
                )
                for t in range(1, n + 1):
                    answer = max(h for h in range(t + 1) if least[h] + t - h <= n)
                    self.assertEqual(b.head_ceiling(n, s, t), answer)

    def test_push_accounting_at_growth_edges(self):
        # Independently replay all p,o appends with both old and new buffers.
        for widths in itertools.product((0, 1, 7, 16, 29, 32, 63, 64), repeat=2):
            capacities = [0, 0]
            peak = 0
            for n in range(1, 514):
                for i, width in enumerate(widths):
                    if n * width > 64 * capacities[i]:
                        old = capacities[i]
                        capacities[i] = max(4, 2 * old)
                        peak = max(peak, sum(capacities) + old)
                self.assertEqual(
                    (8 * sum(capacities), 8 * peak),
                    b.push_peak(n, *((1 << width) - 1 for width in widths)),
                )

    def test_archived_reverse_control(self):
        c = control()
        self.assertEqual(c["bytes"], 42_515_517)
        r = b.inventory(c, 6 << 30)
        self.assertEqual(r["wire_ceiling"], 43_947_277)
        self.assertLessEqual(c["bytes"], r["wire_ceiling"])
        self.assertLessEqual(c["heads"], r["head_ceiling"])
        self.assertGreater(r["growth_overlap"], 0)
        self.assertEqual(
            r["native"]["posting"] - r["preallocated"]["posting"],
            r["slack"] + r["growth_overlap"],
        )

    def test_budget_edges_and_rejections(self):
        c = control()
        r = b.inventory(c, 6 << 30)
        limit = max(*r["native"].values(), *r["verify"].values())
        wire, sweep = r["wire_ceiling"], r["sweep"]
        self.assertTrue(b.decide(c, limit + 1, 1, sweep, wire)["fits"])
        for price in (
            (limit, 1, sweep, wire),
            (limit + 1, 1, sweep, wire - 1),
            (limit + 1, 1, sweep - 1, wire),
        ):
            self.assertFalse(b.decide(c, *price)["fits"])
        for price in ((1, 1, sweep, wire), (2, -1, sweep, wire), (1, 0, 0, wire)):
            with self.assertRaises(ValueError):
                b.decide(c, *price)
        for change in (
            {"rows": 1 << 32},
            {"cap": 0},
            {"heads": c["tokens"]},
            {"giants": c["subjects"]},
            {"labels": 0},
            {"p_range": 1},
            {"s_range": c["subjects"] - 2},
            {"o_range": 1 << 64},
            {"span": 1},
        ):
            with self.assertRaises(ValueError):
                b.inventory(c | change, 6 << 30)

    def test_paired_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            spo, pos = Path(directory) / "s", Path(directory) / "p"
            spo.write_text(
                "source=2 rows=1 cap=1 subjects=1 giants=0 tokens=1 heads=1 span=1 s_range=0 p_range=0 o_range=0"
            )
            one = "source=1 rows=1 labels=1 predicates=1"
            pos.write_text(one)
            c = b.paired(spo, pos)
            self.assertEqual((c["spo_source"], c["pos_source"]), (2, 1))
            self.assertTrue(b.decide(c, b.GIB, 0, b.MIB, b.MIB)["fits"])
            for corrupt in (
                one + " cap=4",
                one + " rows=1",
                one.replace("source=1", "source=0"),
                one.replace("predicates", "pred"),
                one.replace("rows=1", "rows=0"),
            ):
                pos.write_text(corrupt)
                with self.assertRaises(ValueError):
                    b.paired(spo, pos)

    def test_uncertain_inputs_have_unequal_outcomes(self):
        budget = (24 << 30, 1 << 30, 6 << 30, 45 << 30)
        cases = json.loads((ROOT / "sizing.json").read_text())
        for key, expected in (
            ("d400000000", True),
            ("d700000000", True),
            ("d1253567798", False),
        ):
            census = dict(cases[f"wd-singleton-{key}"]["inputs"], giants=0)
            self.assertEqual(expected, b.decide(census, *budget)["fits"])
        upper = b.stress()
        self.assertEqual(upper["heads"], 435_710_805)
        worst = b.decide(upper, *budget, worst=True)
        self.assertFalse(worst["fits"])
        self.assertLess(worst["inventory"]["sweep"], 6 << 30)
        self.assertLess(worst["inventory"]["wire_ceiling"], 45_000_000_000)


if __name__ == "__main__":
    unittest.main()
