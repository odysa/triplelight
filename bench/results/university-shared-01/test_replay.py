"""No compiler, zstd, full graph or live query environment needed."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parent
A = runpy.run_path(str(ROOT / "account.py"))
G = runpy.run_path(str(ROOT / "generate.py"))
I = runpy.run_path(str(ROOT / "images.py"))
DATA = A["records"]()


class PriceTests(unittest.TestCase):
    def setUp(self):
        self.lineage, self.prices, self.report, self.run = deepcopy(DATA)

    def replay(self):
        return A["reconcile"](self.lineage, self.prices, self.report, self.run)

    def reject(self, phrase):
        with self.assertRaisesRegex(ValueError, phrase):
            self.replay()

    def test_committed_prices_and_peak_scope(self):
        arms, held = self.replay()["observed"]
        self.assertEqual(arms["fused"], (1_160_834, 1_654_266, 15_746_336))
        self.assertEqual(arms["pages"][0] - arms["fused"][0], 10_207_979)
        self.assertEqual(arms["group"][0] - arms["fused"][0], 21_313)
        self.assertEqual(held, {"catalogue": 286_745_557, "bounded": 265_800_287})
        self.assertEqual(self.replay()["reordered"][0]["fused"][2], 15_747_388)

    def test_overlapping_masks(self):
        self.report["trials"]["observed"]["layouts"]["fused"]["picks"].append(0)
        self.reject("overlapping")

    def test_missing_residual(self):
        self.prices["observed"]["bounded"].pop(6)
        self.reject("incomplete fallbacks")

    def test_counterfactual_must_pay_its_own_lift(self):
        self.lineage["rotation"]["lift_bytes"] = 0
        self.reject("permutation lift")

    def test_ignored_common_cost(self):
        self.report["trials"]["observed"]["layouts"]["pages"]["with_dictionary_and_lifts"] -= 48
        self.reject("common charge")

    def test_false_eligibility(self):
        offers = self.prices["observed"]["catalogue"]
        declined = next(d for d in offers if d[-1] == 0)
        self.assertEqual(declined[:5], ["Single", 64, 75045, 123241, 34009])
        declined[-1] = 1
        self.reject("admission rule")

    def test_bad_component_and_wrong_resident_charge(self):
        item = self.report["components"]["evidence"][-1]
        item["branch_bytes"] += 4
        self.reject("equal partitions")
        item["branch_bytes"] -= 4
        self.report["trials"]["observed"]["layouts"]["group"]["resident"] -= 16
        self.reject("global framing")

    def test_suboptimal_complete_cover(self):
        arms = self.report["trials"]["observed"]["layouts"]
        arms["fused"] = deepcopy(arms["pages"])
        self.reject("nonminimal")

    def test_underpriced_unchosen_fusion(self):
        offers = self.prices["observed"]["catalogue"]
        item = next(v for v in offers if v[0] == "Fused" and v[1] != 63)
        item[2] -= 1
        self.reject("prices do not explain fusion")

    def test_missing_historical_match(self):
        self.lineage["historical"]["coverage"]["exact_memberships"] -= 1
        self.reject("membership census")

    def test_tie_prefers_fewer_live_bytes(self):
        prices = [["Pages", 1 << i, 10, 12, 10, 1] for i in range(8)]
        prices += [["Group", 255, 80, 79, 80, 1], ["Group", 255, 79, 81, 80, 0]]
        self.assertEqual(A["optimum"](prices, "fused"), (80, 95))
        self.assertEqual(A["optimum"](prices, "single"), (80, 8 * 28))

    def test_denominator_and_intersection_claims(self):
        summary = self.report["trials"]["observed"]["checks"]["fused"]
        summary["rows_checked"][4] -= 1
        self.reject("order coverage")
        summary["rows_checked"][4] += 1
        summary["fallback"] = 0
        self.reject("intersection coverage")

    def test_invalid_image_pin_and_wrong_parent(self):
        self.run["images"]["fused"]["sha256"] = "0" * 64
        self.reject("native payload digests")
        self.lineage["historical"]["dictionary_bytes"] -= 1
        self.reject("dictionary charge")


class StructureTests(unittest.TestCase):
    def test_decimal_brackets_exhaust_small(self):
        for n in (1, 7, 10, 11, 19, 100, 101, 200, 1001):
            front, back = G["bracket_labels"](n, 1)
            events = sorted((str(k) + marker, k, v[k]) for k in range(n)
                            for marker, v in (("!", front), ("~", back)))
            stack = []
            for rank, (s, k, value) in enumerate(events, start=1):
                self.assertEqual(value, rank)
                if s[-1] == "!":
                    stack.append(k)
                else:
                    self.assertEqual(stack.pop(), k)
            self.assertFalse(stack)

    def test_small_projection_relationships(self):
        predicates, columns, summary, lift = G["columns"](False)
        self.assertEqual(len(set(predicates)), 8)
        self.assertEqual((summary["rows"], summary["terms"], len(lift)), (85_000, 35_111, 48))
        rows = []
        for stream in columns:
            self.assertTrue(all(a < b for a, b in zip(stream, stream[1:])))
            by_subject = {}
            for pair in stream:
                by_subject.setdefault(pair >> 22, []).append(pair & G["MASK"])
            rows.append(by_subject)
        self.assertTrue(all(rows[0].keys() == v.keys() for v in rows[1:6]))
        # An appealing shortcut through the two teacher-owned targets fails.
        self.assertTrue(all(rows[6][target] != rows[5][s] for s, (target,) in rows[0].items()))
        subjects = sorted(rows[0])
        def partition(role):
            groups = {}
            for s in subjects:
                groups.setdefault(tuple(rows[role][s]), set()).add(s)
            return {frozenset(v) for v in groups.values()}
        self.assertEqual(partition(0), partition(5))

    def test_checked_structure_and_json(self):
        with self.assertRaisesRegex(ValueError, "out-of-range"):
            I["Cursor"](b"").integer()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            A["unique"]([("wire", 3), ("wire", 4)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
