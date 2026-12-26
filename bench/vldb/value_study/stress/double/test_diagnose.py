"""Synthetic controls and frozen observation checks. No runtime other than Python."""
import json
import math
import unittest

import diagnose as d


def response(text, datatype="double"):
    term = dict(type="literal", datatype=d.XSD + datatype, value=text)
    return json.dumps(dict(head=dict(vars=["s"]), results=dict(bindings=[dict(s=term)]))).encode()


class DoubleFolds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output = d.report()

    def test_arithmetic_can_disagree_without_conversion_loss(self):
        terms, _ = d.source()
        self.assertEqual(self.output["ulp_at_largest"], 128)
        self.assertEqual(d.sums((-1e18, 5.0, 1e18)),
                         dict(left=0.0, kahan=0.0, neumaier=5.0, rational=5.0))
        self.assertEqual(set(d.sums(tuple(map(float, terms))).values()), {5.0})
        # Kahan and the ordinary fold are not aliases on arbitrary inputs.
        self.assertNotEqual(d.sums((1e16, 1.0, 1.0))["kahan"], d.sums((1e16, 1.0, 1.0))["left"])

    def test_associations_and_compensation(self):
        for label, raw, width, wanted in (
            ("single", 6, 3, 5), ("expanded", 90, 6, 10), ("expanded_distinct", 90, 3, 5)
        ):
            model = self.output["models"][label]
            catalan = math.comb(2 * (width - 1), width - 1) // width
            self.assertEqual(sum(model["binary_trees"].values()), raw * catalan)
            self.assertEqual(set(model["binary_trees"]), set(model["sums"]["left"]))
            self.assertEqual(model["changed_from_left"]["kahan"], 0)
            self.assertEqual(model["exact_avg"], "5/3")
            for method in ("neumaier", "rational"):
                self.assertEqual(model["sums"][method], {repr(float(wanted)): raw})
        self.assertEqual(self.output["models"]["expanded"]["binary_trees"],
                         {"0.0": 2688, "5.0": 816, "10.0": 276})

    def test_lexical_distinct_precedes_conversion(self):
        self.assertEqual(d.operands(("5e0", "5.0", "5e0"), True), (5.0, 5.0))
        control = self.output["lexical_control"]
        self.assertEqual((control["rows"], control["rdf_distinct"]), (3, 2))
        self.assertEqual((control["rdf_sum"], control["numeric_sum"]), (10, 5))
        model = self.output["models"]["expanded_distinct"]
        self.assertEqual((model["raw_orders"], model["numeric_orders"]), (90, 6))
        self.assertEqual(model["orders_per_sequence"], [15])
        self.assertEqual(model["sums"]["left"], {"0.0": 60, "5.0": 30})

    def test_no_epsilon_and_no_zero_sign_collapse(self):
        zero = {"s": "0"}
        self.assertEqual(d.classify(zero, zero), "strict")
        self.assertEqual(d.classify(zero, {"s": "+0.0E0"}), "lexical_zero")
        self.assertEqual(d.classify(zero, {"s": "-0.0"}), "numeric")
        self.assertEqual(d.classify({"s": "5e0"}, {"s": "5"}), "other_lexical")
        self.assertEqual(d.classify({"s": "1.0000000000000002"}, {"s": "1"}), "numeric")
        with self.assertRaises(ValueError):
            d.classify(zero, {})

    def test_invalid_or_partial_result_rejected(self):
        for raw in (response("1", "decimal"), response("NaN"), response("Infinity"),
                    response("1e1000"), response("one")):
            with self.assertRaises(ValueError):
                d.read_answer(raw, ("s",))
        with self.assertRaises(ValueError):
            d.read_answer(response("0"), ("s", "a"))
        with self.assertRaises(ValueError):
            d.envelope(("0",) * 7, False)

    def test_projection_and_counterfactual_depend_on_supplied_target(self):
        model = self.output["models"]["single"]
        target = {"s": "5", "a": "1.6666666666666667"}
        row = {"s": "0", "a": "0"}
        self.assertTrue(d.inspect_row(row, target, model)["exact_signed_gain"])
        self.assertFalse(d.inspect_row(row, row, model)["exact_signed_gain"])
        self.assertTrue(d.inspect_row(row, row, model)["exact_signed_loss"])
        invalid = d.inspect_row(dict(s="5", a="0"), target, model)
        self.assertFalse(invalid["left_possible"])
        self.assertTrue(invalid["avg_inconsistent"])
        self.assertFalse(d.inspect_row(dict(s="1"), dict(s="1"), model)["left_possible"])

    def test_frozen_inventory_stays_separate_from_models(self):
        self.assertEqual(len(self.output["cases"]), 60)
        for arm, counts in self.output["counts"].items():
            self.assertEqual(counts["left_possible"], 60)
            self.assertEqual(counts["avg_inconsistent"], 0)
            self.assertEqual(counts["ordered_descending"], 4)
            if arm != "jena":
                self.assertEqual(counts["strict"], 0)
                self.assertEqual(counts["numeric"] + counts["lexical_zero"], 60)
                self.assertEqual(counts["exact_signed_gain"], 0)
                self.assertEqual(counts["exact_signed_loss"], counts["signed_match"])
        self.assertEqual(self.output["counts"]["main"], self.output["counts"]["legacyU"])
        self.assertEqual(self.output["counts"]["main"]["rounded_exact"], 56)
        self.assertEqual(self.output["counts"]["U"]["rounded_exact"], 8)
