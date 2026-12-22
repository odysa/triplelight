"""Adversarial verifier changes to A87 receipts."""
import unittest

from packet_check import OUT, audit, verify


class PhysicalPackets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        variants = audit("citations", OUT)
        key = ("compose","pso",None,352_807,"refund")
        cls.row = variants["sweep"][key]["off"]
        cls.base = variants["off"][key]["off"]

    def test_stable_permutation_must_be_counted(self):
        verify(self.row,self.base,"sweep")
        self.assertGreater(self.row["sorted"], 0)
        with self.assertRaises(ValueError):
            verify(self.row | {"sorted":0},self.base,"sweep")
        with self.assertRaises(ValueError):
            verify(self.row,self.base,"held")

    def test_false_reservations_rebates_or_delivery_fail(self):
        for index,bad in [(14,1<<40),(16,0),(17,1<<40),(19,65537),(24,0),(25,1<<40)]:
            trace = self.row["trace"].copy()
            trace[index] = bad
            with self.subTest(index=index), self.assertRaises(ValueError):
                verify(self.row | {"trace":trace},self.base,"sweep")

    def test_changed_translation_is_rejected(self):
        values = self.row["roles"].copy()
        values[4] -= 1
        with self.assertRaises(ValueError):
            verify(self.row | {"roles":values},self.base,"sweep")


if __name__ == "__main__":
    unittest.main()
