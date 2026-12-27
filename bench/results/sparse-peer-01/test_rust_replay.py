"""In-memory unit controls. These records are never written as evidence."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_replay as r


def mock_panel():
    gate, refs = r.references()
    starts = []
    for slot, arm in enumerate(r.prior.ARMS):
        ns = 1 if arm == "TL" else 2
        values = refs if slot < 4 else refs[::-1]
        starts.append(dict(arm=arm, slot=slot, block=slot//2, ready=True,
                           order="forward" if slot < 4 else "reverse", status="ok",
                           exits=[0,0], terminal="closed", gate=[1,gate],
                           first=[[ns,v] for v in values], repeat=[[ns,v] for v in values]))
    trial = dict(api="rust-json",attempt=1,starts=starts)
    return dict(schema=1,baseline=r.BASE,attempts=[trial])


class PublicChecks(unittest.TestCase):
    def test_arithmetic(self):
        text = r.report(mock_panel())
        self.assertIn("| SELECTs | 240 | 0 | 0 |",text)
        self.assertIn("| first | 2.000 | 2.000 | 60 | 0 | 0 |",text)

    def test_fail_closed(self):
        for case in range(12):
            with self.subTest(case=case), self.assertRaises(ValueError):
                panel = mock_panel()
                trial = panel["attempts"][0]
                starts = trial["starts"]
                s = starts[2]
                match case:
                    case 0: s["ready"] = False
                    case 1: s["terminal"] = "interrupted"
                    case 2: s["first"][1][0] = False
                    case 3: s["first"][1][1] += 1
                    case 4: s["first"].reverse()
                    case 5: s["exits"][1] = 1
                    case 6: s["gate"] = "different"
                    case 7: starts.pop()
                    case 8: trial["api"] = "embedded"
                    case 9: panel["baseline"] = "stale"
                    case 10: s["status"] = "failed"
                    case 11: s["repeat"].pop()
                r.report(panel)

    def test_missing_assignments(self):
        panel = mock_panel()
        starts = panel["attempts"][0]["starts"]
        for s in starts:
            s.update(ready=False,terminal="blocked",status="blocked",exits=[],gate=None,
                     first=[None]*15,repeat=[None]*15)
        starts[0].update(ready=True,status="failed",terminal="different",exits=[0],
                         gate=[None,53375],first=["different"]+[None]*14)
        text = r.report(panel)
        self.assertIn("| SELECTs | 0 | 1 | 239 |",text)
        self.assertNotIn("p99",text)
        starts[0]["gate"][0] = 1
        with self.assertRaises(ValueError):
            r.report(panel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
