"""Freeze active diagonals, collisions and the two full-factor corner cases."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import role_guard_cases as cases, role_guard_prices as prices
from .role_support_family import write


class ForecastChecks(unittest.TestCase):
    def test_products(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            binary, data = root / "oracle", root / "rows.bin"
            prices.compile_profiler(binary)
            for width in (2, 3, 16):
                for family in (cases.lag, cases.collision):
                    rows, left, right = family(width)
                    write(rows, data)
                    q = cases.packet(rows, left, right)
                    expected = prices.masses(q)
                    for arm in ("joint", "role"):
                        result = prices.execute(binary, data, arm, q)
                        for (mode, policy, star), values in prices.variants(result):
                            raw, immediate, guarded, fallback = values
                            for trial in values:
                                self.assertEqual((trial["mass"], trial["diagonal"]), expected[star])
                            for candidate in (guarded, fallback):
                                self.assertLessEqual(prices.events(candidate), prices.events(raw))
                            if arm == "role" and mode == "Marks" and star:
                                if family == cases.lag and policy in ("Meeting", "Paired"):
                                    self.assertEqual(immediate["forward"]-guarded["forward"], width-1)
                                if family == cases.collision:
                                    self.assertEqual(guarded["collisions"], 3)
                                    self.assertEqual(guarded["pairs"], 17)
                                    self.assertEqual(fallback, raw)

    def test_zero_weights_are_ignored(self):
        for width in (2, 16):
            rows, left, right = cases.collision(width)
            q = cases.packet(rows, left, right)
            control = cases.packet(rows, left[1:], right)
            self.assertEqual(prices.masses(q), prices.masses(control))


if __name__ == "__main__":
    unittest.main()
