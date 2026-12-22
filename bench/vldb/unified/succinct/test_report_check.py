"""The comparison must fail on altered answers, grant and payment claims."""
import json
from pathlib import Path
import tempfile
import unittest
from report_check import OUT, check, audit


class Report(unittest.TestCase):
    def setUp(self):
        visits=audit("citations",OUT)
        batch=visits["compose","pso",None,352807,"refund"]
        self.base=batch["off"]
        self.row=batch["match"]
        self.goal=(352807,25059,1)

    def test_rejects_altered_charges(self):
        check(self.row,self.base,self.goal,64<<20)
        self.assertGreater(self.row["offer"][7],0)
        for i,bad in [(0,1),(1,1<<50),(2,0),(4,1<<30),(6,0),(9,1),(10,1<<22)]:
            offer=list(self.row["offer"])
            offer[i]=bad
            with self.subTest(i=i),self.assertRaises(ValueError):
                check(self.row|dict(offer=offer),self.base,self.goal,64<<20)

    def test_rejects_accounting_and_work_faults(self):
        for k,v in [("rows",0),("predicates",0),("reads",3*self.base["reads"]),
                    ("groups",999),("wall_ns",1)]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                check(self.row|{k:v},self.base,self.goal,64<<20)
        with self.assertRaises(ValueError):
            check(self.row,self.base,self.goal,32)

    def test_rejects_false_replay_order(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger=OUT/"citations.jsonl"
            rows=list(map(json.loads,ledger.read_text().splitlines()))
            rows[4],rows[5]=rows[5],rows[4]
            (Path(folder)/ledger.name).write_text("\n".join(map(json.dumps,rows))+"\n")
            with self.assertRaises(ValueError):
                audit("citations",Path(folder))


if __name__=="__main__":
    unittest.main()
