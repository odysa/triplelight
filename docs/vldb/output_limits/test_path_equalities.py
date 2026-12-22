"""Reject duplicated, measured or outside-domain path identities."""

import unittest

from . import path_equalities as stage


class FormulaDomain(unittest.TestCase):
    def test_eligibility(self):
        stage.check(["a", "b"], {"a": 100001}, {"b": 0})
        for domain, additions, measured in [
            (["a", "a"], {"a": 100001}, {}),
            (["a"], {"b": 100001}, {}),
            (["a"], {"a": 100001}, {"a": 100001}),
            (["a"], {"a": 100000}, {}),
            (["a"], {"a": 100001.0}, {}),
            (["a"], {"a": True}, {}),
        ]:
            with self.assertRaises(ValueError):
                stage.check(domain, additions, measured)

    def test_formula_receipt_preserves_the_five_timeouts(self):
        item = (stage.projections.EVIDENCE / "checked.json").read_bytes()
        self.assertEqual(stage.digest(item), stage.CONTROL)
        data = stage.parse(item)
        self.assertEqual(data["additions"], 5)
        self.assertEqual(data["additional_threshold_overlaps"], 3)
        self.assertTrue(data["intervals_consistent"] and data["original_agreement"])
        self.assertEqual(data["summaries"]["secondary"]["untested_equality_attempts"], {"secondary_timeout": 5})

    def test_product_proofs_agree_before_subtracting_overlaps(self):
        remove = stage.factor_products.separate
        self.assertEqual(remove({"a": 101000, "b": 201000}, {"a": 101000}), {"b": 201000})
        with self.assertRaises(ValueError):
            remove({"a": 101000, "b": 201000}, {"a": 201000})

    def test_three_more_formulas_from_five_short_product_proofs(self):
        item = (stage.projections.EVIDENCE / "equations.json").read_bytes()
        self.assertEqual(stage.digest(item), stage.EQUATIONS)
        data = stage.parse(item)
        self.assertEqual(len(data["products"]), 5)
        self.assertEqual(data["confirmed_previous"], 2)
        self.assertEqual(data["earlier_threshold_overlap"], 1)
        self.assertEqual(data["extra"]["above_cap"], 3)
        self.assertTrue(data["original_agreement"] and not data["conflicts"])

    def test_only_one_extra_exclusion_across_eight_new_exact_lengths(self):
        from . import columns

        raw = columns.SYNTAX.with_name("path-equalities.json").read_bytes()
        self.assertEqual(stage.digest(raw), "e906231aed2c3fa81b643fefa91df9e7490f5bedae3a047819b7dc67599e3ad9")
        record = stage.parse(raw)
        first, last = record["projected"], record["cumulative"]
        self.assertEqual(first["corpus"]["independent_excluded"], 1216)
        self.assertEqual(first["delivery"]["exact"]["checked"], 2385)
        self.assertEqual(first["delivery"]["threshold"]["checked"], 97)
        evidence = last["evidence"]
        for name, parent, assigned, examined, prior in [
            ("path_formula", stage.PARENT, 66, 5, dict(threshold=5)),
            ("factor_identities", first["summary"], 273, 3, dict(threshold=2, unknown=1)),
        ]:
            trace = evidence[name]
            self.assertEqual(trace["parent"], parent)
            self.assertFalse(trace["receipt"]["measured"])
            self.assertEqual((trace["assigned"], trace["examined"], trace["prior"]), (assigned, examined, prior))
        self.assertTrue(evidence["factor_identities"]["receipt"]["post_hoc"])
        self.assertEqual(last["corpus"]["independent_excluded"], 1217)
        self.assertEqual(last["corpus"]["combined_excluded"], 1247)
        delivery = last["delivery"]["all"]
        self.assertEqual(delivery["assigned"], 2658)
        self.assertEqual(delivery["exact"]["checked"], 2388)
        self.assertEqual(delivery["threshold"]["checked"], 95)
        self.assertEqual(delivery["unresolved"], 175)
        for label, job in last["attempts"].items():
            self.assertFalse(job["disputes"])
            self.assertEqual(job["native"].get("mismatch", 0), 0)
            if label.endswith("-meeting"):
                self.assertEqual(job["statuses"]["memory_limit"],
                                 dict(prior=344, independent_update=232, refusal=30, unresolved=134,
                                      within_rows=11, blank=1))
