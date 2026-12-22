"""Regression, inverse-credit and controller-fusion checks for A74."""
from contextlib import redirect_stdout
import io
import unittest

from ordinal_check import OUT, audit, audit_factors


class Ordinal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with redirect_stdout(io.StringIO()):
            cls.late = audit("late", OUT, None)["support"]
            cls.wide = audit("wide", OUT, None)["support"]
            cls.ontology = audit("ontology", OUT, None)["support"]

    def test_eight_unproductive_probes_are_charged(self):
        def fixed(arm):
            return self.late["pso", 1, 11, arm, "refund"]

        old, new = fixed("rank"), fixed("seeded")
        self.assertEqual(new["probe_words"], 8)
        self.assertEqual(new["probe_hits"], 0)
        self.assertEqual(new["read_bytes"]-old["read_bytes"], 64)
        self.assertEqual(new["source_bytes"]-old["source_bytes"], 64)
        self.assertLess(new["read_bytes"], fixed("scalar")["read_bytes"])

    def test_endpoint_allowance_is_restricted_to_complete_pso(self):
        first = self.wide["pso", None, 1, "seeded", "refund"]
        self.assertEqual(first["initial_words"], 13)
        self.assertEqual(first["probe_words"], 13)
        self.assertEqual(first["probe_hits"], 13)
        for (order, fixed, _, _, _), row in self.wide.items():
            if order == "spo" or fixed is not None:
                self.assertEqual(row.get("initial_words", 0), 0)
                self.assertEqual(row.get("continuous", 0), 0)

    def test_single_shared_slot_and_tampered_receipts(self):
        key = "pso", None, 71496, "seeded", "refund"
        row = self.ontology[key]
        self.assertEqual(row["shared_slots"], 1)
        self.assertEqual(row["tracked_predicates"], 5)
        for field, changed in [("probe_words", 10**9), ("probe_hits", row["probe_words"]+1),
                               ("initial_words", 3), ("continuous", 0), ("shared_slots", 5),
                               ("recovered", row["recovered"]+1), ("read_bytes", row["read_bytes"]+8)]:
            altered = dict(self.ontology)
            altered[key] = dict(row, **{field:changed})
            with self.assertRaises(ValueError):
                audit_factors(altered, 3)


if __name__ == "__main__":
    unittest.main()
