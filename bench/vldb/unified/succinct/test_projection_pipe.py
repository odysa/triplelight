"""A92 projected path and immutable A91 comparison checks."""

import copy
import unittest

import pipe_check
from projection_pipe import ARCHIVE, PIN, accepts, compare, validate


class Projected(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current = validate(ARCHIVE, "stream", "distributed", None, pin=PIN, admits=accepts)
        cls.old = validate(pipe_check.ARCHIVE, "stream", "distributed", None)

    def test_unchanged_control_requires_the_identical_input_and_reads(self):
        compare("stream", self.old, self.current)
        for case in ("input", "image", "control"):
            changed = copy.deepcopy(self.current)
            if case == "input":
                changed[0]["subjects"] -= 1
            elif case == "image":
                changed[1]["plain"]["image"] = "0" * 64
            else:
                changed[3]["plain", 0, 7438]["off"]["reads"] += 8
            with self.subTest(case=case), self.assertRaises(ValueError):
                compare("stream", self.old, changed)

    def test_projected_rows_are_charged_and_flat_reader_stays_fixed(self):
        key = "plain", 0, 7438
        self.assertEqual(self.old[3][key]["pull"]["receipt"][0], 0)
        self.assertEqual(self.current[3][key]["pull"]["receipt"][0], 1)
        self.assertGreater(self.current[3][key]["paid"]["receipt"][8], 0)
        flat = validate(ARCHIVE, "flat", "distributed", None, pin=PIN, admits=accepts)
        prior = validate(pipe_check.ARCHIVE, "flat", "distributed", None)
        compare("flat", prior, flat)
        flat[3][key]["quarter"]["buffered"] += 1
        with self.assertRaises(ValueError):
            compare("flat", prior, flat)

    def test_keep_rare_regression_and_dense_guard(self):
        rare = validate(ARCHIVE, "stream", "rare", None, pin=PIN, admits=accepts)[3]["plain", 0, 1]
        self.assertGreater(rare["pull"]["reads"], rare["off"]["reads"])
        self.assertEqual(rare["paid"]["reads"], rare["off"]["reads"])
        wide = validate(ARCHIVE, "stream", "wide", None, pin=PIN, admits=accepts)[3]["plain", 0, 7438]
        self.assertLess(wide["pull"]["reads"], wide["off"]["reads"])
        self.assertEqual(wide["paid"]["receipt"][0], 0)


if __name__ == "__main__":
    unittest.main()
