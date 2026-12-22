"""Clipped cursor independence, residual losses and modified receipt checks."""
from contextlib import redirect_stdout
import io
import unittest

from carry_check import OUT, audit, independence


class Carry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with redirect_stdout(io.StringIO()):
            cls.flat, cls.flat_modes = audit("flat-three", OUT, None)
            cls.wide, cls.wide_modes = audit("wide", OUT, None)

    def test_omitted_active_plane_and_residual_permutation_loss(self):
        for order in ("spo", "pso"):
            k = order, None, 12289, "seeded", "refund"
            self.assertGreater(self.flat_modes["off"][k]["read_bytes"], self.flat[k]["read_bytes"])
            self.assertLess(self.flat_modes["both"][k]["read_bytes"], self.flat[k]["read_bytes"])
        k = "pso", None, 86019, "seeded", "refund"
        self.assertLess(self.wide_modes["both"][k]["read_bytes"], self.wide_modes["off"][k]["read_bytes"])
        self.assertGreater(self.wide_modes["both"][k]["read_bytes"], self.wide[k]["read_bytes"])

    def test_direction_and_budget_are_checked_separately(self):
        key = "pso", None, 12289, "seeded", "refund"
        for directions, attr in [(("forward",), "source_bytes"), (("inverse",), "read_bytes"),
                                 (("both", "inverse"), "read_bytes"),
                                 (("both", "inverse"), "consumed")]:
            modes = {d: dict(t) for d, t in self.flat_modes.items()}
            for mode in directions:
                record = modes[mode][key]
                modes[mode][key] = dict(record, **{attr: record[attr]+8})
            with self.assertRaises(ValueError):
                independence(modes)


if __name__ == "__main__":
    unittest.main()
