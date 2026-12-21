"""Challenge both the closed-interval proof and the frozen physical predictions."""
import unittest

from overlap_collect import FIXED
from overlap_graph import ARMS, CASES, Layout, registration
from overlap_price import batches, enclose, predict
from overlap_release import accounting
from role_checks import records
from role_layout import Prefix
from role_release import digest


class EndpointPrice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = Layout()

    def test_design(self):
        fixed = registration()
        self.assertEqual(digest(fixed), FIXED)
        self.assertEqual(len(set(map(tuple, fixed["assignments"]))), 336)
        self.assertEqual(len({tuple(q["names"]) for q in fixed["queries"]}), 24)
        self.assertEqual(fixed["triples"], 371162)

    def test_different_sources_of_savings(self):
        variants = {a: predict(self.layout, CASES[4], 11, a) for a in ARMS}
        self.assertEqual(variants["all"]["trace"]["scan_rows"], 2048)
        self.assertEqual(variants["all"]["trace"]["target_blocks"], 8)
        self.assertEqual((variants["all"]["packed"], variants["all"]["asked"]), (1, 90544))
        self.assertEqual(variants["words"]["trace"]["words"], 33)
        self.assertEqual(variants["words"]["asked"], 20496)
        self.assertEqual(variants["words"]["packed"], 1)
        narrow = {a: predict(self.layout, CASES[11], 11, a) for a in ("all", "words")}
        self.assertEqual((narrow["all"]["packed"], narrow["all"]["asked"]), (0, 97698))
        self.assertEqual((narrow["words"]["packed"], narrow["words"]["asked"]), (1, 32496))
        for i in (1, 3):
            answer = predict(self.layout, CASES[i], 11, "empty")
            self.assertEqual((answer["packed"], answer["asked"], answer["payload"]), (1, 0, 0))
        single = predict(self.layout, CASES[8], 11, "words")
        self.assertEqual((single["trace"]["words"], single["trace"]["target_blocks"]), (1, 1))
        # A disjoint pair can have overlapping closed intervals.
        same_extent = predict(self.layout, CASES[9], 64, "words")
        self.assertGreater(same_extent["asked"], 0)
        self.assertGreater(same_extent["payload"], 0)

    def test_every_alignment_at_domain_edges(self):
        for base in (0, (1 << 64) - 4000):
            values = tuple(base + 5*i for i in range(773))
            for start in range(256):
                end = start + len(values)
                original = Prefix("pos", start, end, values, end + 41)
                for a, b in ((0, 0), (0, 772), (17, 465), (64, 130), (772, 772)):
                    lo, hi = values[a], values[b]
                    clipped = enclose(original, lo, hi)
                    self.assertLessEqual(clipped.frames(), original.frames())
                    groups = list(batches(clipped, lo, hi, True))
                    self.assertEqual(groups, [list(values[a:b + 1])])
                    required = len({x >> 6 for x in groups[0]})
                    self.assertLessEqual(required, min(len(clipped.values), 1 + (hi >> 6) - (lo >> 6)))

    def test_missing_bytes_and_early_exclusion(self):
        good = ["packed_batch words=2 source=13501 target=13881 fixed=4208",
                "packed_scratch source=local requested=18089"]
        self.assertEqual(accounting(records(good), 11)["packed"], 1)
        with self.assertRaisesRegex(ValueError, "reservation mismatch"):
            accounting(records([good[0], good[1][:-1] + "8"]), 11)
        with self.assertRaisesRegex(ValueError, "unnecessary direct work"):
            accounting(records([*good, "packed_overlap state=empty"]), 11)
        with self.assertRaisesRegex(ValueError, "single batch cap"):
            accounting(records([good[0].replace("words=2", "words=1"), good[1]]), 11)
