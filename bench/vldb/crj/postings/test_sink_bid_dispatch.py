"""Check independent priced forecasts and the dispatch allowlist."""
from copy import deepcopy
import unittest

from .relay_dispatch import read_ledger
from .report import RESULTS
from .sink_bid_dispatch import compare


class PublicBids(unittest.TestCase):
    def test_every_tariff_and_control(self):
        runs = read_ledger(RESULTS / "sink" / "bids.jsonl")
        counts = compare(runs)
        self.assertEqual(len(runs["runs"]), 130)
        self.assertEqual(counts["bid4-4"]["paid"], 910461)
        self.assertEqual(counts["bid4-items"]["free_rounds"], 452275)
        self.assertEqual(counts["bid1-events"]["events"], counts["sink1"]["events"])
        for key in ("alpha", "dual", "credit", "discount", "unread_credit", "same_key", "raw_ids"):
            changed = deepcopy(runs)
            row = next(r for r in changed["runs"] if r["policy"] == "bid4-4")
            row[key] = row.get(key, 0) + 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(changed)
