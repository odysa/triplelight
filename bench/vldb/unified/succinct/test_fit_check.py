"""Detect unfunded, misclassified or unreported constrained purchases."""
import unittest

from fit_check import BASE, OUT, PREVIOUS, audit, reference, verify


class Constrained(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, old, current = next(x for x in audit("ontology", OUT) if x[0] == 256)
        cls.key = ("compose", "pso", 1152921504606885071, 512, "refund")
        cls.old, cls.row = old[cls.key]["match"], current[cls.key]["match"]
        cls.ample = reference("ontology", BASE / "priced", pin=PREVIOUS, role="table",
                               packet="priced", checkpoint="remaining")[cls.key]
        cls.cap = 256 << 10

    def test_actual_regression_is_counted(self):
        self.assertTrue(verify(self.key, self.row, self.old, self.ample, self.cap))
        self.assertEqual((self.old["reads"], self.row["reads"]), (170208, 206432))
        self.assertFalse(verify(self.key, self.old, self.old, self.ample, self.cap))

    def test_sticky_refusal_and_heap_bound(self):
        bill = self.old["offer"].copy()
        bill[9] = 0
        with self.assertRaises(ValueError):
            verify(self.key, self.row, self.old | {"offer": bill}, self.ample, self.cap)
        with self.assertRaises(ValueError):
            verify(self.key, self.row, self.old, self.ample, self.row["trace"][7]-1)
        with self.assertRaises(ValueError):
            verify(("moved", *self.key[1:]), self.row, self.old, self.ample, self.cap)

    def test_uncapped_cost_is_required(self):
        control = self.ample["eager"]
        bill = control["offer"].copy()
        bill[1] = self.row["range"][6]-1
        with self.assertRaises(ValueError):
            verify(self.key, self.row, self.old, {"eager": control | {"offer": bill}}, self.cap)


if __name__ == "__main__":
    unittest.main()
