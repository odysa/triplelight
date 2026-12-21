"""Check both the feasible tape range and the measured accounting identities."""
from collections import Counter, defaultdict
from copy import deepcopy
import json
import unittest

from .ordinal_dispatch import DIRECTORY, compare, envelope
from .relay_dispatch import read_ledger


def demand_orders(n, current=(), distinct=0):
    if len(current) == n:
        yield current
        return
    for ordinal in range(distinct+1):
        yield from demand_orders(n, current+(ordinal,), max(distinct, ordinal+1))


class Envelope(unittest.TestCase):
    def test_exact_integer_interval_for_every_small_multiset(self):
        # Enumerate each possible stream of first-occurrence ordinals
        # once. Small thresholds force all four byte widths to appear.
        instances = 0
        cuts = (1, 2, 4)
        for n in range(1, 9):
            support = defaultdict(set)
            bounds = {}
            for order in demand_orders(n):
                instances += 1
                mass = tuple(sorted(Counter(order).values(), reverse=True))
                starts = [order.index(b) if b in order else n for b in cuts]
                latest = [sum(mass[:b]) for b in cuts]
                report = envelope(n, len(mass), starts, latest, cuts)
                # Independent replay switches to a wider code permanently.
                charge = sum(1+sum(b <= max(order[:i]) for b in cuts) for i in range(1, n+1))
                self.assertEqual(charge, report["suffix"])
                support[mass].add(charge)
                bounds[mass] = (report["minimum"], report["maximum"])
            for multiset, (lo, hi) in bounds.items():
                self.assertEqual(support[multiset], set(range(lo, hi+1)))
        self.assertEqual(instances, 5295)

    def test_impossible_delays_and_frequency_bins_are_rejected(self):
        for starts, last in [([5, 5, 9], [5, 7, 9]), ([3, 6, 9], [3, 8, 9]),
                             ([3, 4, 9], [4, 5, 9]), ([0, 2, 9], [4, 6, 9])]:
            with self.assertRaises(ValueError):
                envelope(9, 4, starts, last, (1, 2, 4))


class RedactedOrdinals(unittest.TestCase):
    def setUp(self):
        self.obs = json.loads((DIRECTORY / "observer.json").read_bytes())
        self.ledger = read_ledger(DIRECTORY / "runs.jsonl")

    def test_schedules_and_answers_are_unchanged(self):
        actual = compare(self.obs, self.ledger)
        self.assertEqual(actual, json.loads((DIRECTORY / "report.json").read_bytes()))
        self.assertEqual(actual["runs"], 90)
        self.assertEqual(actual["observer_statuses"], dict(ok=9, timeout=1))
        for width in ("1", "4"):
            plain, suffix = [actual["totals"][s+width] for s in ("plain", "suffix")]
            self.assertEqual(plain["replay_bytes"], 108_908_232)
            self.assertEqual(suffix["replay_bytes"], 63_297_703)
            self.assertEqual(plain["scratch_bytes"]-suffix["scratch_bytes"],
                             plain["replay_bytes"]-suffix["replay_bytes"])

    def test_order_identity_forecast_work_and_privacy_are_checked(self):
        for field in ("events", "rect_no", "peak_bytes", "replay_bytes", "raw_id"):
            changed = deepcopy(self.ledger)
            row = next(r for r in changed["runs"] if r["policy"] == "suffix4")
            row[field] = row.get(field, 0)+1
            with self.assertRaises(ValueError):
                compare(self.obs, changed)
        for change in ("movement", "privacy", "answer"):
            new = deepcopy(self.obs)
            row = next(r for r in new["cases"] if r["id"] == "c2rpqs/234")
            if change == "movement":
                row["first_rows"][0] += 1
            elif change == "privacy":
                row["raw_id"] = 42
            else:
                row["typed"][0] += 1
            with self.assertRaises(ValueError):
                compare(new, self.ledger)
