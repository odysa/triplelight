"""Verify factorized demand accounting and exhaustively check the singleton bound."""
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import posting_fan as fan
from corpus_deferred import RESULTS, encoded, parse
from posting_receipts import read
from worker import worker_env

ROOT = RESULTS / "crj-posting-fan"


class FanAccounting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = read(ROOT / "ledger.json.gz")
        cls.report = fan.report(cls.receipt)

    def test_replay_and_staging_identity(self):
        self.assertEqual(encoded(self.report), (ROOT / "report.json").read_bytes())
        self.assertEqual(len(self.report["memory"]), 11)
        for trace in self.report["memory"].values():
            self.assertEqual(trace["staged_input"], 729971088)
            self.assertEqual(trace["replay"], 1900968)
            self.assertEqual(trace["staged_total"] - trace["factor_crj"], 731872056)
            self.assertEqual(trace["unexplained"], 0)

    def test_projection_losses_and_price_dependence(self):
        for arm, missed, minimum in (("meeting", 1501457, 4573431), ("relay-meeting", 1575282, 4431269)):
            traces = self.report["demand"][arm]
            self.assertEqual(traces["fan-restrict"]["min_singleton_projections"], minimum)
            self.assertEqual(traces["fan-restrict"]["lookup"], 6464924)
            self.assertEqual(traces["fan-single"]["lookup"], 5152334)
            result = self.report["prices"][arm]
            self.assertTrue(result["exact_dominates"])
            self.assertEqual(result["restrict_minus_exact"]["calls"], missed)
            self.assertIsNone(result["models"]["common"]["best"]["fan-single"])
            self.assertIsNotNone(result["models"]["fill_only"]["best"]["fan-single"])
            for model in result["models"].values():
                self.assertIsNone(model["best"]["fan-restrict"])

    def test_hit_bound_over_all_short_width_sequences(self):
        choices = list(product((1, 2, 3, 7), (False, True))) + [(8, False)]
        for size in range(5):
            for hits in product(choices, repeat=size):
                projected = sum(p for _, p in hits)
                single = sum(p and w == 1 for w, p in hits)
                skipped = sum(w*w for w, _ in hits)
                row = dict(rows=skipped + 64, pairs=64, mask_hits=size, mask_fills=1, mask_bytes=294912,
                           mask_restricted=projected, mask_skipped=skipped)
                observed = fan.observed_mask(row, "fan-restrict")
                self.assertLessEqual(observed["min_singleton_projections"], single)
                self.assertGreaterEqual(observed["max_nonsingleton_hits"], sum(w > 1 for w, _ in hits))

    def test_transactions_and_strict_projection(self):
        for mutation in ("typed", "prior", "policy", "mask_bytes", "staged", "events", "secret", "fills",
                         "hits", "impossible", "swapped", "missing"):
            data = deepcopy(self.receipt)
            runs = data["runs"]["fan1"]
            exact = runs["meeting-fan-exact"]["rows"][0]
            if mutation == "typed":
                exact["typed"][0] -= 1
            elif mutation == "prior":
                data["settings"]["prior_sha256"] = "0" * 64
            elif mutation == "policy":
                exact["mask_restricted"] = 1
            elif mutation == "mask_bytes":
                exact["mask_bytes"] += 8
            elif mutation == "staged":
                exact["peak_bytes"] += 8
            elif mutation == "events":
                exact["events"] -= 2
            elif mutation == "secret":
                exact["payload"] = "excluded"
            elif mutation == "fills":
                exact["mask_fills"] -= 1
            elif mutation == "hits":
                exact["mask_hits"] = True
            elif mutation == "impossible":
                exact["mask_skipped"] = exact["mask_hits"] + 1
            elif mutation == "swapped":
                runs["meeting-fan-exact"], runs["meeting-fan-single"] = (
                    runs["meeting-fan-single"], runs["meeting-fan-exact"])
            else:
                runs["relay-meeting-1"]["rows"].clear()
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                fan.report(data)

    def test_recapture_is_one_process_one_question(self):
        case = SimpleNamespace(key=fan.KEY, query="synthetic", variables=["x"])
        with TemporaryDirectory() as temp, patch.object(fan.trial, "session") as session:
            worker = session.return_value.__enter__.return_value
            worker.ask.return_value = ({"status": "timeout"}, None)
            path = Path(temp)
            fan.collect("binary", path, case, "meeting", "fan-exact", path / "samples", path / "log")
            worker.ask.assert_called_once_with("synthetic")
            mode, binary, config = session.call_args.args
            self.assertEqual((mode, binary), ("ids", "binary"))
            env = worker_env(config)
            self.assertEqual(env["TL_CRJ"], "meeting")
            self.assertEqual(env["TL_CRJ_FACTOR"], "fan-exact")
            self.assertEqual(env["TL_CRJ_LOG"], str(path / "log"))
            self.assertEqual(parse((path / "samples").read_bytes()),
                             {"status": "timeout", "id": fan.KEY, "batches": []})


if __name__ == "__main__":
    unittest.main()
