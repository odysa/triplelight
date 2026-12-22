"""Payment, closure and input-binding controls for the reverse probes."""
import copy
import unittest

from pipe_check import ARCHIVE, audit, validate, verify


class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = validate(ARCHIVE, "flat", "distributed", None)[3]
        cls.completion = cls.rows["plain", 0, 7438]

    def test_replay_and_deficit_are_charged(self):
        case = self.completion
        expected = case["paid"]
        self.assertGreater(expected["receipt"][8], 0)
        for field, value in ((0,0),(1,1),(2,0),(3,0),(4,1<<20),(5,0),(6,0),(7,0),(8,1<<24),(9,0),(10,0)):
            changed = copy.deepcopy(expected)
            changed["receipt"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(changed, case["off"], eligible=True, n=7438, stop=7438)

    def test_controller_compares_against_same_stop(self):
        case = self.rows["plain",0,1]
        self.assertEqual(case["paid"]["reads"], case["off"]["reads"])
        with self.assertRaises(ValueError):
            verify(case["paid"], case["off"] | {"reads": 0}, eligible=True, n=7438, stop=1)

    def test_rare_and_projected_negatives_are_preserved(self):
        flat = validate(ARCHIVE, "flat", "rare", None)[3]["plain",0,1]
        self.assertGreater(flat["pull"]["reads"], 30 * flat["off"]["reads"])
        self.assertEqual(flat["paid"]["reads"], flat["off"]["reads"])
        for kind in ("ontology", "citations"):
            projected = audit(kind)["stream"][3]
            for batch in projected.values():
                self.assertEqual(batch["paid"]["reads"], batch["off"]["reads"])
                self.assertFalse(batch["paid"]["receipt"][0])


if __name__ == "__main__":
    unittest.main()
