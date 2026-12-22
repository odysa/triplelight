"""Check table costs independently of the producer and measured ledgers."""
from collections import Counter
import itertools
from types import SimpleNamespace
import unittest

import histogram_check as h


def part(values,linked,ordinal):
    rows=list(zip(values,range(len(values))))
    literals=len(values) if not linked else 1+sum(a!=b for a,b in itertools.pairwise(values))
    d=len(set(values))
    width=(d-1 if ordinal else max(values)-min(values)).bit_length()
    return SimpleNamespace(p=7,carrier=0,n=len(rows),width=width,rows=rows,
                           literal_count=literals,events=values,linked=linked,ordinal=ordinal,
                           runs=1+sum(a>b for a,b in itertools.pairwise(values)),
                           private_ids=d*int(ordinal),words=8*((width*literals+63)//64))


def count(data):
    profile=h.Event.profile(data)
    out=h.bill()
    profile.add({(7,0),(7,2)},out)
    return out


class Histogram(unittest.TestCase):
    def test_sparse_counterexample(self):
        values=[33*i for i in (*range(1,8),0)]
        r=count(part(values,False,False))
        a,b=r["natural"],r["histogram"]
        self.assertEqual((a["natural_runs"],b["table_bins"],b["table_keys"]),(2,256,8))
        self.assertLess(a["held"],b["held"])
        self.assertLess(a["peak_run_bytes"],b["peak_run_bytes"])
        self.assertLess(a["cache_reads"]+a["packed_reads"],b["cache_reads"]+b["packed_reads"])
        self.assertEqual(a,r["static"])
        self.assertEqual(a,r["adaptive"])

    def test_exact_gate_and_one_extra_packed_pass(self):
        for flip in (True,False):
            values=[(31-i//4 if flip else i//4)*257 for i in range(128)]
            r=count(part(values,True,True))
            self.assertEqual(r["natural"],r["static"])
            a=r["adaptive"]
            self.assertEqual(a["table_parts"],flip)
            self.assertEqual(a["table_replay_reads"],(5+24+16)*flip)
            if flip:
                self.assertEqual(a["table_writes"],64)
                self.assertEqual(a["table_avoided"],32)
                self.assertLess(a["peak_run_bytes"],r["natural"]["peak_run_bytes"])
            else:
                self.assertEqual(a,r["natural"])

    def test_three_codes_and_all_empty_or_partial_selections(self):
        trials=0
        for n in range(2,8):
            for values in itertools.product((0,1,3),repeat=n):
                d=len(set(values))
                if d<2:
                    continue
                repeats=sum(a==b for a,b in itertools.pairwise(values))
                for linked in ((False,True) if repeats else (False,)):
                    for ordinal in (True,False):
                        data=part(values,linked,ordinal)
                        p=h.Event.profile(data)
                        r=count(data)
                        self.assertEqual(r["histogram"]["table_keys"],d)
                        self.assertEqual(r["histogram"]["table_writes"],p.domain+n-linked*repeats)
                        self.assertEqual(r["natural"]["copies"],linked*repeats)
                        self.assertEqual(r["natural"]["active_runs"],p.runs)
                        old=r["natural"]
                        for key in ("static","adaptive"):
                            new=r[key]
                            self.assertLessEqual(new["held"],old["held"])
                            self.assertLessEqual(new["ordered"],old["ordered"])
                            self.assertLessEqual(new["peak_run_bytes"],old["peak_run_bytes"])
                            self.assertLessEqual(new["packed_reads"]+new["cache_reads"],
                                                 old["packed_reads"]+old["cache_reads"])
                        usage={"adaptive":Counter(),"histogram":Counter()}
                        p.add({(7,2)},usage)
                        p.add({(6,0)},usage)
                        self.assertEqual(usage["adaptive"],usage["histogram"])
                        self.assertEqual(usage["adaptive"]["target_rows"],0)
                        self.assertEqual(usage["adaptive"]["peer_rows"],n)
                        self.assertEqual(usage["adaptive"]["unselected_rows"],n)
                        trials+=1
        self.assertEqual(trials,12276)

    def test_read_budget_for_any_eligible_replay(self):
        for n in range(2,257):
            for c in range(2,n+1):
                old=10*n+4*c+20
                new=n+c+8*c+5+8*((c+7)//8)+(n+6)//8
                self.assertLessEqual(new,old)

    def test_debit_even_retired_heads(self):
        for n in (5,6):
            r=count(part([3,1,0,1,2,3][:n],False,False))
            self.assertEqual(r["adaptive"]["table_provisional"],3*(n==6))
            self.assertEqual(r["natural"]["held"],r["adaptive"]["held"])
        earlier=count(part([0,1,2,3,0,1,2],False,False))
        self.assertEqual(earlier["adaptive"]["table_replayed"],0)
        self.assertEqual(earlier["static"]["table_parts"],1)
        self.assertEqual(earlier["adaptive"]["held"],8)

    def test_matched_aggregate_archives(self):
        from pathlib import Path
        import axis_panel
        import degree_panel
        root=Path(__file__).resolve().parent/"evidence"
        tags=((8,("stair8",)),(16,("stair16",)),(30,("rounded",)),(73,("rankgap",)),
              (128,("witness","real","skew","wide")),(129,("boundary","interleave")),
              (249,("challenge",)),(256,("links","ranks","excess","real","skew","wide")))
        n=Counter()
        for cap,labels in tags:
            for tag in labels:
                matched={}
                for variant in ("z","b"):
                    src=root/f"hist-{tag}-{cap}-{variant}-v50.jsonl.gz"
                    header=next(axis_panel.records(src))
                    self.assertEqual((header["revision"],header["binary"]),
                                     ("5544c1da3241ea06a8a30a192369b2302fca2413",
                                      "5d8cfe6dbc3f6036b137f5714453a15b39ab51b601ce1a7797b4db5935b983af"))
                    self.assertEqual(header["pricing"],[1,0,0,0] if cap in (30,249) else [1,1,1,1])
                    self.assertEqual((header["cap"],header["aggregate"]),(cap,variant))
                    if matched:
                        self.assertEqual(matched,header["data"])
                    matched=header["data"]
                    n["ledgers"]+=1
                    for result in degree_panel.replay(src):
                        n[result["task"]]+=result["queries"]
                    def builds(path):
                        for row in axis_panel.records(path):
                            if row.get("task")=="build":
                                yield row["case"],row["layout"],row["image_sha256"]
                    built=list(builds(src))
                    n["archives"]+=len(built)
                    if tag not in ("stair8","stair16","links"):
                        old=root/f"inline-{tag}-{cap}-{variant}-v49.jsonl.gz"
                        self.assertEqual(built,list(builds(old)))
                        n["legacy"]+=len(built)
                    for row in axis_panel.records(src):
                        mode=row.get("task")
                        if mode not in h.PLANS:
                            continue
                        for event in row["events"]:
                            n[mode+"_tables"]+=event["table_parts"]
                            n[mode+"_replay"]+=event["table_replayed"]
                            n[mode+"_heads"]+=event["table_provisional"]
        self.assertEqual((n["ledgers"],n["archives"],n["legacy"]),(34,231,189))
        for mode in h.MODES:
            self.assertEqual(n[mode],1400)
        self.assertEqual(n["natural_tables"],0)
        self.assertEqual(n["static_tables"],8288)
        self.assertEqual(n["adaptive_tables"],13381)
        self.assertEqual(n["adaptive_replay"],13381-8288)
        self.assertEqual(n["adaptive_heads"],245939)
        self.assertEqual(n["histogram_tables"],27449)
