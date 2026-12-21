"""Exhaustive tiny-path oracle and structural checks on real donor receipts."""
import csv
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import unittest

from donor_choice import Offer, envelope, independent, optimal, price
from donor_data import candidates
from donor_report import replay
from donor_runs import profile

ROOT = Path(__file__).resolve().parents[2] / "results/system-sp2-v1"


def brute(offers, sizes, call):
    """All physical frame subsets, allowing overreads of arbitrary gaps."""
    points = []
    for mask in product((0, 1), repeat=len(sizes)):
        charge = sum(size * x for size, x in zip(sizes, mask))
        charge += call * sum(x and not y for x, y in zip(mask, (0, *mask)))
        saved = sum(o.saved for o in offers if mask[o.first] and mask[o.last])
        points.append((saved, charge))
    return points


def best(points, num, den):
    return max((den * saved - num * cost, saved) for saved, cost in points)


class Oracle(unittest.TestCase):
    def test_all_three_frame_paths(self):
        # 8 donor length vectors, 3^5 offer labels, three call prices
        # and three cache mixtures. Zero denotes an absent offer.
        edges = [(0, 0), (0, 1), (1, 1), (1, 2), (2, 2)]
        checked = 0
        for sizes in product((1, 3), repeat=3):
            for weights in product((0, 2, 5), repeat=5):
                offers = [Offer(i, w, *edges[i]) for i, w in enumerate(weights) if w]
                for call in (0, 2, 4):
                    points = brute(offers, sizes, call)
                    for cold in range(3):
                        choice = optimal(offers, sizes, call, cold, 2)
                        row = price(choice, sizes, call, reuse=True)
                        score = 2 * row["saved"] - cold * row["charged"]
                        self.assertEqual((score, row["saved"]), best(points, cold, 2))
                        checked += 1
        self.assertEqual(checked, 17_496)

    def test_complementarity_and_gap_prefetch(self):
        offers = [Offer(1235, 261, 0, 1), Offer(1236, 306, 1, 2)]
        lengths = (105, 329, 105)
        self.assertEqual(independent(offers, lengths, 0), [])
        self.assertEqual(optimal(offers, lengths, 28), offers)
        self.assertEqual(optimal(offers, lengths, 29), [])
        ends = [Offer(1, 8, 0, 0), Offer(2, 8, 2, 2)]
        lens = (4, 1, 4)
        self.assertEqual(independent(ends, lens, 5), [])
        self.assertEqual(optimal(ends, lens, 5), ends)
        point = price(ends, lens, 5, reuse=True)
        self.assertEqual((point["payload"], point["calls"], point["gain"]), (9, 1, 2))

    def test_every_supported_line_matches_the_exhaustive_hull(self):
        lengths = (4, 11, 3, 12, 20, 6)
        offers = [Offer(i, w, i, i + 1) for i, w in enumerate((13, 7, 5, 10, 2))]
        for call in (0, 2, 9):
            points = brute(offers, lengths, call)
            curve = list(envelope(offers, lengths, call))
            for i, (low, (saved, charge, _)) in enumerate(curve):
                high = curve[i + 1][0] if i + 1 < len(curve) else Fraction(1)
                # If the line is optimal at both endpoints it is optimal
                # throughout. No two affine lines can cross twice.
                for p in (low, high):
                    num, den = p.numerator, p.denominator
                    self.assertEqual(den * saved - num * charge, best(points, num, den)[0])
        with self.assertRaisesRegex(ValueError, "invalid donor"):
            optimal([Offer(0, 1, 0, 2)], lengths, 64)

    def test_distinct_pos_rows_are_mandatory(self):
        altered = dict(pos=[[60, 1, True], [60, 230, False]], osp=[40, 40])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            candidates(altered, 512)

    def test_nonconsecutive_or_misaligned_boundaries_end_a_run(self):
        choices = [Offer(0, 40, 0, 1), Offer(1, 40, 1, 2), Offer(3, 40, 2, 3)]
        positions = [[62, rank, True] for rank in (1, 258, None, 514)]
        measured = profile(choices, positions, [100] * 4, capped=True, carry=True)
        self.assertEqual((measured["runs"], measured["payload"]), (3, 600))


class Evidence(unittest.TestCase):
    def test_all_journals_and_independent_reads(self):
        replay(ROOT)
        summary = json.loads((ROOT / "donor-prices.json").read_bytes())
        self.assertEqual([r[-1] for r in summary["checks"]], ["verified"] * 6)
        shared = summary["AS"]["sharing"]
        self.assertEqual((shared["single"], shared["double"]), (46, 1209))
        self.assertEqual(shared["logical"]["carry"]["payload"], shared["unique"])
        self.assertEqual(shared["constant_key"]["restart"]["calls"], 68)
        self.assertEqual(summary["all"]["64"]["cold_choice"], [])
        self.assertEqual(summary["all"]["0"]["cold_choice"],
                         [[1235, 261, 2021, 2022], [1236, 306, 2022, 2023]])
        with (ROOT / "donor-frontier.csv").open() as f:
            points = list(csv.DictReader(f))
        self.assertEqual(points[-1]["cold_share_boundary"], "63/67")
