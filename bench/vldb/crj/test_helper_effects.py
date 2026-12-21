"""Corrupt each physical ledger while retaining correct answer digests."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_trials import inspect
from helper_effects import timings, verify
from replay_campaign import fixture, unpack

ROOT = Path(__file__).resolve().parents[2] / "results/crj-frontier-helpers"


class Helpers(unittest.TestCase):
    def test_unpaid_events_and_excess_roles(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            cases = fixture(d / "reference", dict(split="assistance"))["cases"]
            unpack(ROOT / "assistance-ids-diagnostic", d / "worker")
            _, rows = inspect(d / "worker")
            case = cases[0]
            control = rows["meeting"][0]["batches"][0]
            batch = rows["guarded4"][0]["batches"][0]
            verify(batch, control, case)
            for key, value in [("assisted", batch["assisted"] + 1),
                               ("exposures", 2 * batch["rounds"] + 1),
                               ("sources", 2 * control["sources"] + 1),
                               ("pairs", batch["pairs"] + 1)]:
                with self.subTest(field=key), self.assertRaises(ValueError):
                    verify({**batch, key: value}, control, case)

    def test_both_worker_orders_must_contribute_to_each_block(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp) / "worker"
            unpack(ROOT / "held-http-timed", run)
            _, rows = inspect(run)
            good = rows["guarded"]
            timings(good, "http")
            with self.assertRaisesRegex(ValueError, "unbalanced"):
                timings(good[:-1], "http")
            with self.assertRaisesRegex(ValueError, "timed failure"):
                timings([{**good[0], "status": "timeout"}, *good[1:]], "http")
