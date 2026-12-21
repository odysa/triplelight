"""Check the training-only choice and its transfer without reading future scores."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import corpus_v3_transfer as transfer
from corpus_pack import RESULTS, digest, encoded


class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = RESULTS / "crj-corpus"
        with patch.object(transfer, "synthetic", wraps=transfer.synthetic) as generated:
            cls.training = transfer.training(cls.folder)
            generated.assert_called_once_with(cls.folder, "train")

    def test_known_decisions_and_exposure(self):
        raw = encoded(transfer.risk.exact(self.training))
        self.assertEqual(raw, (self.folder / "v3/training.json").read_bytes())
        self.assertEqual(digest(raw), "1359ee7ad0cb46449ac05346e979561d5ff5d71c10d07f9a409b259a0e7073ec")
        self.assertEqual(len(self.training["train"]["counts"]), 45)
        self.assertEqual(len(self.training["train"]["excluded"]), 9)
        self.assertEqual(len(transfer.ARMS), 10)
        for model in self.training["choices"].values():
            self.assertEqual(model["pure_ties"], ["union-meeting", "seal-meeting"])
            for kind in ("pure", "mixed"):
                self.assertEqual(model[kind]["weights"], {"union-meeting": 1})
                self.assertEqual(model[kind]["ratio"], 1)

    def test_locked_deployment_and_equal_training_tie(self):
        values = {a: [20, 2] for a in transfer.ARMS}
        values["seal-meeting"] = [2, 2]
        filtered = transfer.eligible(dict(x=values, y=None, z={a: [0, 0] for a in transfer.ARMS}))
        self.assertEqual(filtered["excluded"], dict(y="unmatched", z="zero endpoint"))
        with patch.object(transfer.risk, "fit", side_effect=AssertionError("refit")):
            output = transfer.score(filtered, self.training["choices"])
        self.assertEqual(set(output["locked"].values()), {"union-meeting"})
        self.assertEqual(output["performance"]["union-meeting"]["pooled_ratio"], 10)
        self.assertEqual(output["performance"]["seal-meeting"]["pooled_ratio"], 1)
        with self.assertRaisesRegex(ValueError, "missing transferred"):
            transfer.eligible(dict(x={a: v for a, v in values.items() if a != "weighted4-paired"}))

    def test_missing_memo_is_unrelated_but_a_missing_training_arm_excludes_the_row(self):
        arms = dict(main=dict(normalized={"a": {}, "b": {}}))
        totals = {}
        for arm in transfer.ARMS:
            totals[arm] = dict(selected=["a", "b"])
            batch = dict(eligible=True, events=10, items=3)
            arms[arm] = dict(normalized={k: dict(batches=[batch]) for k in ("a", "b")})
        totals["seal-meeting"]["selected"] = ["a"]
        results = transfer.test_panel(dict(arms=arms, pricing=dict(totals=totals)))
        self.assertEqual(list(results["counts"]), ["a"])
        self.assertEqual(results["excluded"], {"b": "unmatched"})

    def test_training_must_match_before_scoring(self):
        with TemporaryDirectory() as tmp, patch.object(transfer.review, "report") as observed:
            root = Path(tmp)
            (root / "v3").mkdir()
            (root / "v3/training.json").write_bytes(b"changed\n")
            with self.assertRaisesRegex(ValueError, "training decisions changed"):
                transfer.evaluate(root, self.training)
            observed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
