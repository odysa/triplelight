"""Exercise mismatches that would invalidate the guarded writer comparisons."""

from copy import deepcopy
from pathlib import Path
import unittest

if __package__:
    from .pos_guard_builds import receipts, stale, validate
else:
    from pos_guard_builds import receipts, stale, validate


DATA = Path(__file__).resolve().parents[2] / "docs/adaptive-frames-v1"


def pick(source, variant):
    return next(b for b in receipts(DATA / source) if b["phase"] == "final"
                and b["suite"] == "bsbm" and b["variant"] == variant)


class GuardBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = pick("cap-builds.jsonl.gz", "cap500")
        cls.best = pick("guard-builds.jsonl.gz", "500-best")
        cls.raw = pick("guard-builds.jsonl.gz", "500-raw")
        cls.minimum = cls.raw["plan"]["cost"]

    def test_refuse_a_cost_improvement_that_uses_more_space(self):
        validate(self.raw, self.base, self.minimum)
        self.assertGreater(self.raw["delta"][0], 0)
        self.assertLess(self.minimum, self.best["plan"]["cost"])
        mislabeled = dict(self.raw, variant="500-best", policy="best")
        with self.assertRaisesRegex(ValueError, "guard failed"):
            validate(mislabeled, self.base, self.minimum)

    def test_require_receipts_and_traffic(self):
        validate(self.best, self.base, self.minimum)
        for path, bad in [
            (("plan", "magic"), "RDFIDX06"),
            (("plan", "cap"), 129),
            (("plan", "optimum"), self.best["plan"]["cost"]),
            (("delta", 0), -1),
            (("plan", "scans", 0, "osp_reads"), "0"),
            (("plan", "scans", 1, "pos_bytes"), "1"),
            (("oracle", "comparisons", 3, "checked_rows"), 65536),
            (("files", "osp", "sha256"), "f" * 64),
        ]:
            with self.subTest(path=path):
                root = deepcopy(self.best)
                current = root
                for field in path[:-1]:
                    current = current[field]
                current[path[-1]] = bad
                with self.assertRaises(ValueError):
                    validate(root, self.base, self.minimum)

    def test_stale_preflight_is_preserved(self):
        self.assertEqual(stale(DATA), 24)
