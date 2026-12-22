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
