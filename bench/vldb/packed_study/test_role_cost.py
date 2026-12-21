"""Control forecasts, rank ownership and the terminal short-frame counterexample."""
from dataclasses import replace
import unittest

from role_cost import choose, study
from role_layout import BLOCK, MAX, Layout, Prefix
from role_payload_plan import Arm, PRIOR, capacity, forecast, primary
from role_release import digest, read


class PhysicalModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ordinary = read(PRIOR)
        cls.layout = Layout(cls.ordinary["setup"]["snapshot"])

    def test_all_prior_raw_frames_and_postings(self):
        self.assertEqual(digest(study(self.ordinary)),
                         "e58fe36b2ecf694276c2a20c48c3d33fdfab431a5dea9d82a0946bf5270b0e87")

    def test_original_graph_exact_bytes(self):
        self.assertEqual(len(self.layout.lengths), 4 * 151)
        for p in self.layout.prefixes.values():
            self.assertGreaterEqual(p.rows % BLOCK, 63)
            if len(p.values) >= 512:
                self.assertLessEqual((p.values[-1] >> 6) - (p.values[0] >> 6) + 1, len(p.values) // 2)
        snapshot = self.ordinary["setup"]["snapshot"]
        corrupted = dict(snapshot, graph="0" * 64)
        with self.assertRaisesRegex(ValueError, "graph"):
            Layout(corrupted)

    def test_thresholds_and_owner_controls(self):
        prefix = self.layout.prefixes
        for key in ("minimum", "reverse", "upper"):
            self.assertEqual(choose([prefix["rare"], prefix[key]], "fence"), "scalar")
        sides = [prefix["reverse"], prefix["all"]]
        base = Arm(11, "fence")
        self.assertTrue(forecast(self.layout, sides, base, 0)["skipped"])
        just_owners = replace(base, owners=True)
        refusal = forecast(self.layout, sides, just_owners, 0)
        self.assertEqual(refusal["route"], "scalar")
        self.assertGreater(refusal["wanted"], capacity(11, "pos"))
        both = replace(just_owners, span=True)
        accepted = forecast(self.layout, sides, both, 0)
        self.assertEqual((accepted["route"], accepted["owner"]), ("fence", "pos"))
        self.assertLess(accepted["wanted"], capacity(11, "pos"))
        self.assertEqual(forecast(self.layout, sides, replace(base, cache=12), 0), refusal)
        self.assertEqual(forecast(self.layout, sides, replace(both, cache=12, owners=False), 0), accepted)

    def test_primary_preregistration(self):
        self.assertEqual(digest(primary()), "17129baf42591c8c1034d777d459788677d6c9b8069e2e43921b9a41b34158ec")


class Ownership(unittest.TestCase):
    def check_word(self, p, candidates):
        selected = p.select(candidates)
        direct = p.words(candidates)
        exact = p.exact(candidates)
        self.assertTrue(selected <= direct)
        self.assertTrue(selected <= exact)
        for extra, max_rows in ((direct - selected, 62), (direct - exact, 61)):
            if extra:
                self.assertEqual(extra, {p.frame(p.rows - 1)})
                self.assertEqual(p.rows, p.end)
                self.assertTrue(1 <= p.rows % BLOCK <= max_rows)

    def test_sharp_counterexamples(self):
        # A consecutive 256-ID first block followed by a short final block.
        # Choose the widest possible candidate word crossing the final fence.
        for gap, cutoff in ((0, 62), (1, 61)):
            for n in range(1, 256):
                values = tuple(range(1 + gap, 257 + n + gap))
                p = Prefix("pos", 0, len(values), values, len(values))
                candidates = [256, 319]
                self.check_word(p, candidates)
                self.assertEqual(len(p.words(candidates) - p.select(candidates)), int(n <= cutoff))
                self.assertEqual(len(p.words(candidates) - p.exact(candidates)), int(n <= cutoff and gap > 0))

    def test_all_offsets_seams_and_maximum_id(self):
        for start in range(BLOCK):
            for size in (1, 2, 61, 62, 63, 255, 256, 257, 512, 701):
                for step in (1, 67):
                    values = tuple(MAX - step * i for i in reversed(range(size)))
                    end = start + size
                    for more in (0, 1):
                        p = Prefix("pos", start, end, values, end + more)
                        for probes in ([], [0, MAX], [MAX - 63, MAX - 1], values[::57]):
                            self.check_word(p, probes)
                        # Disjoint sorted batches can duplicate only the
                        # previous last frame. Save it across empty batches.
                        seen = set()
                        for i in range(0, size, 73):
                            pages = p.words(values[i:i + 73])
                            self.assertTrue(not seen or not pages or min(pages) >= max(seen))
                            seen |= pages
                        self.assertEqual(seen, p.frames())


if __name__ == "__main__":
    unittest.main()
