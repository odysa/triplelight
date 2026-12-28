"""Synthetic inputs only. No graph data, answer files or capture required."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

LOCAL = Path(__file__).resolve().parent
sys.path[:0] = [str(LOCAL),str(LOCAL.parent)]
import replay as r
import verify as v


def fixture():
    expected = {k:[3,str(i)*64] for i,k in enumerate((v.ORDER[0],*v.PANEL),start=1)}
    expected[v.ORDER[-1]][0] = 10782
    matches = []
    for i,key in enumerate(v.ORDER):
        shape = dict(distinct=6553 if i==3 else 3, maximum=28 if i==3 else 1, literal_occurrences=0)
        matches.append(dict(case=key,status="match",typed=expected[key][:],counters=[2,1,0,7],structure=shape))
    first = dict(profile="augmented",graph_triples=v.TRIPLES,timeout_s=1800,integrity=True,
                 controls_passed=True,qualified=[v.ORDER[2]],records=deepcopy(matches[:3])+[
                     dict(case=v.ORDER[3],status="timeout")])
    later = deepcopy(first)
    later["timeout_s"] = 10800
    later["records"][-1]["status"] = "exchange_deadline"
    def ledger(values):
        return dict(zip(r.METRICS.split(),values,strict=True))
    active = ledger([1,1,1,0,7,0,4,3,1,2,1,1,2,1,0])
    other = dict(active,class_bound=0,taxonomy_bound=7)
    meters = [active,ledger([1]+[0]*14),other,active]
    raw = dict(arm="raw-memo",issue=None,integrity=True,canary=active.copy(),
               records=[dict(deepcopy(row),memo=d.copy()) for row,d in zip(matches,meters,strict=True)])
    alt = dict(arm="equivalent",issue=None,integrity=True,canary=None,records=matches)
    pins = ["a"*64,"b"*64]
    data = dict(format="path-processor-supplement-v1",parents=pins[:],first_attempt=deepcopy(r.FIRST),
                graph_triples=v.TRIPLES,timeout_s=1800,methods=[raw,alt])
    return expected,first,later,data,pins


class TestReplay(unittest.TestCase):
    def trial(self):
        self.expected,self.first,self.later,self.data,self.pins = fixture()
        self.raw,self.alt = self.data["methods"]
        self.target = self.raw["records"][-1]
        self.memo = self.target["memo"]

    def setUp(self):
        self.trial()

    def score(self):
        result = r.score(v,self.expected,self.first,self.later,self.data,self.pins)
        self.assertEqual((result["stock_direct"],result["panel"]),(5,6))
        self.assertTrue(all(c["added_stock_cases"]==0 for c in result["methods"]))
        return result

    def invalid(self):
        with self.assertRaises(ValueError):
            self.score()

    def test_distinct_credit(self):
        raw,alt = self.score()["methods"]
        self.assertEqual(raw["skipped_grounded_calls"],2)
        self.assertTrue(raw["reuse_demonstrated"])
        self.assertTrue(alt["method_match"])
        self.assertIsNone(alt["skipped_grounded_calls"])
        self.data["methods"].pop()
        self.memo.update(class_bound=5,hits=2,reused_zero=0,reused_one=0)
        (item,) = self.score()["methods"]
        self.assertTrue(item["method_match"])
        self.assertFalse(item["reuse_demonstrated"])

    def test_failures_persist(self):
        for status in sorted(r.FAILURES - {"unissued"}):
            self.raw["records"][-1] = dict(case=v.ORDER[3],status=status)
            result = self.score()
            self.assertEqual(result["target_mismatch_observed"],status=="mismatch")
            self.assertFalse(result["methods"][0]["method_match"])
            self.assertTrue(result["methods"][1]["method_match"])
        self.raw.update(issue="compile",integrity=False,canary=None,
                        records=[dict(case=k,status="unissued") for k in v.ORDER])
        self.assertFalse(self.score()["methods"][0]["method_match"])
        self.trial()
        self.raw.update(issue="postflight",integrity=False)
        result = self.score()["methods"][0]
        self.assertFalse(result["method_match"])
        self.assertIsNone(result["skipped_grounded_calls"])

    def test_history(self):
        self.data["parents"].reverse()
        self.invalid()
        self.trial()
        self.data["first_attempt"]["issued"] = 1
        self.invalid()
        self.trial()
        self.later["records"][-1]["status"] = "mismatch"
        self.invalid()
        self.trial()
        self.first = None
        self.invalid()
        self.trial()
        self.data["methods"].reverse()
        self.invalid()

    def test_failure_gate(self):
        self.raw["records"][0] = dict(case=v.ORDER[0],status="timeout")
        self.invalid()
        self.raw["records"][2:] = [dict(case=k,status="unissued") for k in v.ORDER[2:]]
        self.assertFalse(self.score()["methods"][0]["controls_passed"])
        self.trial()
        self.raw["records"][-1] = dict(case=v.ORDER[-1],status="unissued")
        self.invalid()
        self.raw.update(issue="acquisition",integrity=False)
        self.assertFalse(self.score()["methods"][0]["method_match"])

    def test_rejected_answer_and_leaks(self):
        for fields in ({"wire":1},{"typed":[10782,"0"*64]},{"structure":{}},
                       {"counters":[0,0,1,2]},{"memo":None},{"status":"timeout"}):
            self.trial()
            self.target.update(fields)
            self.invalid()
        self.trial()
        self.target["structure"]["maximum"] = 27
        self.invalid()
        self.trial()
        self.alt["records"][1]["structure"]["literal_occurrences"] = 1
        self.invalid()
        self.trial()
        self.alt["records"][-1]["memo"] = self.memo
        self.invalid()

    def test_meter(self):
        for field,bad in (("hits",5),("replacements",0),("checked",3),("conflicts",True),
                          ("conflicts",1),("executors",0),("miss_one",0),("reused_one",-1),
                          ("stars",0),("occupied",65537),("unexpected",4)):
            self.trial()
            self.memo[field] = bad
            self.invalid()
        self.trial()
        self.raw["canary"].update(replacements=0,occupied=3)
        self.invalid()
        self.trial()
        self.raw["records"][2]["memo"] = self.memo
        self.invalid()


if __name__=="__main__":
    unittest.main()
