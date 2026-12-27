"""Check overlap with the earlier guard panel using only successful case IDs and row counts."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "vldb/wdbench/guard_replay")]
import records
import verify as guards


class MatchedCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = guards.load(guards.ROOT / "evidence.json")
        guards.identity(cls.old)
        cls.cells = records.read((HERE / "observations.json.gz").read_bytes())

    def historical(self, api, worker, arm):
        runs = self.old["builds"][worker]["runs"]
        answers = runs[f"{api}/{arm}"]["observations"]
        self.assertEqual(list(answers), guards.CASES)
        return {key: terms[0] for key, (grade, terms, _) in answers.items() if grade == "ok"}

    def current(self, api, arm):
        rows = self.cells[api, arm]["samples"]
        self.assertEqual([r["case"] for r in rows], guards.CASES)
        return {r["case"]: r["typed_rows"] for r in rows if r["reference"] == "match"}

    def test_same_panel(self):
        for api in records.MODES:
            with self.subTest(interface=api):
                self.assertEqual(self.historical(api, "W5", "star"), self.current(api, "X-crj-select"))
                for guard, policy in (("star", "X"), ("both", "X-combined")):
                    matches = self.current(api, policy)
                    self.assertEqual(self.historical(api, "W5", guard) | {"c2rpqs/176": 1134}, matches)
                    self.assertEqual(matches | {"c2rpqs/462": 21, "paths/128": 276},
                                     self.historical(api, "J71", guard))


if __name__ == "__main__":
    unittest.main()
