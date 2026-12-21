"""Small negative checks and article totals for bounded first-overflow search."""
from collections import Counter
import gzip
import json
import unittest

from check_page_transfer import RESULTS
from output_schedule import Trace
from page_branch_check import replay, tree
from page_branch_proof import Proof
from page_branch_run import aggregate

DIRECTORY = RESULTS/"vldb-pos-page-branch-v1"


class Branch(unittest.TestCase):
    def test_malformed_trace(self):
        trace = Trace((0,1),(58,58))
        stats, cuts = tree(trace,False,"0000ff05",1,"Improved",2)
        self.assertEqual((stats["improvements"], cuts),(1,[]))
        for stream in ("0000ff", "0001ff05", "0000ff04", "0000ffff", "00000001",
                       "000000010001ff00ff00ff05", "0000ff050000ff05"):
            with self.assertRaises(ValueError):
                tree(trace,False,stream,len(stream)//8,"Improved",2)
        with self.assertRaises(ValueError):
            replay(trace,False,[0,0])

    def test_wrong_cover(self):
        trace = Trace(tuple(range(80)), (6207,)*80)
        proof = Proof(trace,True,[0]*80)
        with self.assertRaisesRegex(ValueError, "incomplete branch cover"):
            proof.prove({0:{}},[0],0,1,2)
        with self.assertRaisesRegex(ValueError, "unsupported branch deletion"):
            proof.prove({},[0],0,1,3)

    def test_frozen_totals(self):
        data = json.loads(gzip.decompress((DIRECTORY/"certificate.json.gz").read_bytes()))
        report = aggregate(data["controls"])
        self.assertEqual(data["summary"],report)
        for section in report.values():
            self.assertEqual([section[k] for k in ("cases","initial","known","best","certified","exact")],
                             [30,774,713,750,732,24])
            self.assertEqual([(v["pairs"],v["censored"]) for v in section["trials"].values()],
                             [(761,14),(750,6),(750,6)])
        proof = json.loads((DIRECTORY/"proof.json").read_bytes())
        self.assertEqual(set(proof), {k for k,v in data["controls"].items()
                                      if v["certified"] and v["best"] > v["lower"]})
        totals = Counter()
        for counts in proof.values():
            totals.update({k:v for k,v in counts.items() if k != "arm"})
        self.assertEqual((totals["nodes"],totals["visited"],totals["intervals"]),
                         (34037,33754,25547865))
        self.assertEqual(totals["visited"],sum(totals[k] for k in
                                               ("capacity","price","count","branches")))
