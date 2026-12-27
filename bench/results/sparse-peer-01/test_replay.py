"""Read-only controls for the public projection."""
import copy
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


class Evidence(unittest.TestCase):
    def setUp(self):
        self.data = r.load()

    def test_complete_report(self):
        expected = (r.HERE / "results.md").read_text(encoding="utf-8")
        self.assertEqual(r.report(self.data), expected)
        self.assertEqual(r.dist(list(range(60, 0, -1))), [30, 57, 60])

    def test_denominators(self):
        observed = []
        for trial in self.data["attempts"]:
            for start in trial["starts"]:
                observed.extend([start["gate"]] + start["first"] + start["repeat"])
        self.assertEqual((len(observed), observed.count(None)), (744, 248))
        self.assertEqual(sum(row[1] == 0 for row in observed if row), 64)

    def test_independent_reduction(self):
        # Arithmetic check using direct products instead of sums of logarithms.
        for t, goals in ((0, [46.0185636092381, 92.65491294770602]),
                         (2, [8.096161971240075, 12.37181242843356])):
            starts = self.data["attempts"][t]["starts"]
            for phase, expected in zip(r.PHASES, goals, strict=True):
                values = []
                for i in range(0, 8, 2):
                    pairs = {s["arm"]: s[phase] for s in starts[i:i+2]}
                    ratios = [b[0]/a[0] for a, b in zip(pairs["TL"], pairs["OX"], strict=True)]
                    values.append(math.prod(ratios)**(1/15))
                self.assertAlmostEqual(median(values), expected, places=10)
                groups = r.comparisons(starts, phase)
                for value, record in zip(values, groups, strict=True):
                    self.assertAlmostEqual(value, record["geo"], places=10)

    def test_reject_edits(self):
        for action in range(13):
            with self.subTest(action=action), self.assertRaises(ValueError):
                data = copy.deepcopy(self.data)
                base, failed, rerun = data["attempts"]
                rows = base["starts"]
                match action:
                    case 0: data["attempts"].pop(1)
                    case 1: failed["starts"][1]["first"][0] = [1, 504]
                    case 2: failed["starts"][0]["status"] = "ok"
                    case 3: rows[1]["repeat"].pop()
                    case 4: rows[0]["first"][0][1] += 1
                    case 5: rows[2]["first"][1][0] = 0
                    case 6: rows[3]["gate"] = None
                    case 7: rows[4]["first"].reverse()
                    case 8: rows.reverse()
                    case 9: rerun["starts"][0]["exits"] = [0, 1]
                    case 10: rerun["starts"][0]["first"][0][0] = True
                    case 11: rows[1]["extra"] = 1
                    case 12: failed["starts"].pop()
                r.report(data)

    def test_equal_answer_swap_changes_commitment(self):
        cells = self.data["attempts"][0]["starts"][0]["first"]
        self.assertEqual(cells[0][1], cells[7][1])
        cells[0], cells[7] = cells[7], cells[0]
        changed = (json.dumps(self.data, separators=(",", ":")) + "\n").encode()
        self.assertNotEqual(hashlib.sha256(changed).hexdigest(), r.EVIDENCE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
