"""Mutation controls for the eight observed worker phases."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import replay as r


class Clocks(unittest.TestCase):
    def setUp(self):
        self.rows = r.read_csv(ROOT/"observations.csv")

    def test_observations(self):
        rows = r.check(ROOT)
        self.assertEqual(len(rows), 8)
        self.assertEqual(sum(int(x["calls"]) for x in rows), 488)
        self.assertEqual(sum(int(x["calls"]) for x in rows if x["worker"]=="owned"), 480)
        for x in rows:
            total = sum(int(x[k]) for k in ("open_ns","query_ns","drop_ns","residual_ns"))
            self.assertEqual(total, int(x["process_ns"]))

    def test_published_intervals(self):
        lines = [line for line in (ROOT/"README.md").read_text(encoding="utf-8").splitlines()
                 if line.startswith(("| 1 |", "| 2 |"))]
        expected = []
        for row in r.check(ROOT):
            fields = [row["pair"],row["engine"],"Probe" if row["worker"]=="probe" else "Workload",
                      row["calls"],row["open_ms"]]
            for key in ("query_ns", "residual_ns", "process_ns"):
                fields.append(f"{int(row[key])/1e6:.3f}")
            expected.append("| " + " | ".join(fields) + " |")
        self.assertEqual(lines, expected)

    def test_assignment_loss(self):
        for changed in (self.rows[1:], self.rows+[self.rows[0]], list(reversed(self.rows))):
            with self.assertRaises(ValueError):
                r.reconcile(changed)

    def test_worker_mix(self):
        for key,value in (("engine","Oxigraph"),("worker","owned"),("calls","120"),("position","2")):
            changed = [dict(self.rows[0],**{key:value}), *self.rows[1:]]
            with self.assertRaises(ValueError):
                r.reconcile(changed)

    def test_units(self):
        for text in ("1.000", "1.0000000","1e-6","0.000000","-1.000000","622.248842ms"):
            with self.assertRaises(ValueError):
                r.reconcile([dict(self.rows[0],open_ms=text),*self.rows[1:]])

    def test_interval(self):
        for field,val in (("process_ns","1"),("drop_ns","-1"),("query_ns","2.0"),("process_ns",str(2**64))):
            with self.assertRaises(ValueError):
                r.reconcile([dict(self.rows[0],**{field:val}),*self.rows[1:]])

    def test_bad_pin(self):
        with self.assertRaises(ValueError):
            r.check(ROOT, pin="wrong")

    def test_added_or_lost_field(self):
        row = dict(self.rows[0], extra="missing")
        with self.assertRaises(ValueError):
            r.reconcile([row,*self.rows[1:]])
        del self.rows[0]["calls"]
        with self.assertRaises(ValueError):
            r.reconcile(self.rows)


if __name__=="__main__":
    unittest.main()
