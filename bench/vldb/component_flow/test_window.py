"""Preserve the omitted-arm failure and finite window edge cases."""

import gzip
import io
import json
import unittest
from hashlib import sha256

from . import linear_model, physical
from .linear_inputs import ARTIFACTS
from .window_model import SHALLOW, predict_deep
from .window_verify import verify_shallow


class Windows(unittest.TestCase):
    def test_failed_window_launch_is_exactly_reconstructible(self):
        failed = json.loads((ARTIFACTS / "window-failed.json").read_bytes())
        plan = json.loads((ARTIFACTS / "window-plan.json").read_bytes())
        with gzip.open(ARTIFACTS / "physical.tsv.gz", "rb") as f:
            raw = b"".join(line.rstrip(b"\n") + b"\t0\t0\n" for line in f)
        self.assertEqual(failed["shallow"]["uncompressed_sha256"], sha256(raw).hexdigest())
        self.assertEqual(failed["shallow"]["observed"], raw.count(b"\n"))
        self.assertEqual(failed["deep"]["observed"], 0)
        for key in ("deep", "shallow"):
            self.assertEqual(failed[key]["expected"], plan[key]["tickets"])
        i = failed["ticket"] - 1
        self.assertEqual(i, len(physical.ARMS))
        self.assertEqual(SHALLOW[i], failed["expected_arm"])
        self.assertEqual(raw.splitlines()[i].split(b"\t")[2].decode(), failed["observed_arm"])
        with self.assertRaisesRegex(ValueError, failed["reason"]):
            verify_shallow(io.BytesIO(raw), plan["shallow"]["tickets"])

    def test_clipped_window_and_first_denied_lookup(self):
        case = linear_model.Case("chain", 16, False)
        for label, size in (("window-batch", 24), ("window-linear-batch", 16)):
            peak = 16 * size + 64
            complete = predict_deep(case, label, peak, 17, 1 << 20)
            self.assertEqual((complete["decision"], complete["reads"]), ("Empty", 33))
            self.assertEqual(predict_deep(case, label, peak - 1, 17, 1 << 20)["decision"], "Workspace")
            for t in range(8, complete["work"]):
                cut = predict_deep(case, label, peak, 17, t)
                self.assertEqual(cut["decision"], "WorkLimit")
                self.assertLessEqual(cut["reads"], cut["work"])

    def test_directory_counts_differ_at_equal_owner_counts(self):
        a, b = [
            predict_deep(
                linear_model.Case(shape, 4096, False), "window-linear-batch", 32 << 20, 4097, 1 << 22
            )
            for shape in ("chain", "fan")
        ]
        self.assertEqual(a["work"], b["work"])
        self.assertEqual(a["reads"], b["reads"])
        self.assertEqual((a["directory"], b["directory"]), (8203, 523))


if __name__ == "__main__":
    unittest.main()
