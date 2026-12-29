"""Offline adversarial checks on copies of the public records."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
import checks
import metrics
import verify


class ClosedTrial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table=checks.read()
        cls.data=verify.replay()

    def reject(self, group, choose, **edits):
        t=deepcopy(self.table)
        row=next(c for c in t[group] if choose(c))
        row.update(edits)
        with self.assertRaises(ValueError):
            metrics.summary(t)

    def test_inventory(self):
        s=self.data
        self.assertEqual((s["services"],s["assignments"],s["matches"]),(470,794,598))
        self.assertEqual(len(s["controls"]),54)
        self.assertEqual(len(s["physical"]),72)
        self.assertEqual(len(s["pairs"]),168)
        self.assertEqual([r["audit_exit"] for r in s["phases"].values()],[0,3,3])
        self.assertEqual(sum(x["failure_http"]==503 for x in self.table["calls"]),98)
        self.assertEqual(Counter(r["exit_code"] for r in self.table["workers"]),{0:235,-15:235})

    def test_broken_slot(self):
        for key in ("traces","workers","calls"):
            for which in ("lost","duplicate","reorder"):
                t=deepcopy(self.table)
                if which=="lost":
                    t[key].pop()
                elif which=="duplicate":
                    t[key].append(t[key][0])
                else:
                    t[key][0],t[key][1]=t[key][1],t[key][0]
                with self.assertRaises(ValueError):
                    metrics.summary(t)

    def test_identity(self):
        self.reject("calls",lambda r:r["sample"]=="repeat",sample="first")
        self.reject("calls",lambda r:r["block"]==1,block=2)
        self.reject("calls",lambda r:r["arm"]=="I",arm="T")
        self.reject("calls",lambda r:r["api"]=="http",api="ids")
        self.reject("calls",lambda r:r["budget_mib"]==2,budget_mib=4)
        t=deepcopy(self.table)
        t["reports"]["timed"]["diagnostic_receipt"]="0"*64
        with self.assertRaises(ValueError):
            checks.verify(t)

    def test_typed_verdicts_and_controls(self):
        self.reject("calls",lambda r:r["case"]=="c3",rows=30)
        self.reject("calls",lambda r:r["case"]=="c2",status="memory_limit")
        self.reject("calls",lambda r:r["case"]=="c1",bytes=0)
        self.reject("calls",lambda r:r["status"]=="match",rows=234)
        self.reject("calls",lambda r:r["failure_http"]==503,failure_http=200)
        self.reject("calls",lambda r:r["status"]=="memory_limit",status="match",rows=235,bytes=1)

    def test_no_failed_baseline(self):
        failed=[x for x in self.data["cells"] if x["arm"] in "SU"]
        self.assertEqual(len(failed),8)
        self.assertTrue(all(x["correct"]==0 and x["outcomes"]=={"memory_limit":18} and not x["verified_high"]
                            and not x["ratio_eligible"] and not set(metrics.CLOCKS).intersection(x) for x in failed))
        self.assertFalse(any(r[k] in "SU" for r in self.data["pairs"] for k in ("arm","denominator")))
        calls=[x for x in self.table["calls"] if x["phase"]=="timed"]
        cells,pairs=metrics.timing(calls,set())
        self.assertFalse(pairs)
        self.assertEqual(sum("native_ns" in x for x in cells),28)

    def test_incomplete_pair(self):
        calls=deepcopy([x for x in self.table["calls"] if x["phase"]=="timed"])
        high={(api,a) for api in checks.APIS for a in checks.ARMS[2:]}
        row=next(x for x in calls if x["api"]=="ids" and x["sample"]=="first" and x["arm"]=="T")
        row["status"]="memory_limit"
        cells,pairs=metrics.timing(calls,high)
        self.assertEqual(len(pairs),168-12)
        self.assertTrue(any(x["correct"]==17 and not x["ratio_eligible"] and "native_ns" not in x for x in cells))
        with self.assertRaises(ValueError):
            metrics.timing(calls[:-1],high)

    def test_elapsed_and_exit(self):
        self.reject("calls",lambda r:True,native_ns=0)
        self.reject("calls",lambda r:True,wall_ns=1)
        self.reject("workers",lambda r:True,cgroup_peak_bytes=(13<<30))
        self.reject("workers",lambda r:True,exit_code=1)
        self.reject("workers",lambda r:True,peak_rss_kib=0)
        self.reject("workers",lambda r:True,resident_pages=0)

    def test_wrong_charges(self):
        for mode in ("packed","compact","single","adaptive","plain","bits","span"):
            self.reject("traces",lambda r:r["mode"]==mode and r["decision"]=="accepted",scc_bytes=1)
        self.reject("traces",lambda r:r["mode"]=="span",fresh_bytes=22808)
        self.reject("traces",lambda r:r["mode"]=="span",component_peak_bytes=409424)
        self.reject("traces",lambda r:r["mode"]=="span",domain_complete=0)
        self.reject("traces",lambda r:r["mode"]=="bits",id_bytes=409424)
        self.reject("traces",lambda r:r["mode"]=="adaptive" and r["decision"]=="accepted",rank_bytes=2)
        self.reject("traces",lambda r:r["mode"]=="single" and r["decision"]=="declined",domain_complete=1)
        self.reject("traces",lambda r:r["decision"]=="accepted",edge_seeks=12)
        self.reject("traces",lambda r:r["decision"]=="declined",decision="accepted")

    def test_five_diagnostic_allocations(self):
        span=[r for r in self.data["physical"] if r["phase"]=="diagnostic" and r["api"]=="ids" and r["arm"]=="T"]
        self.assertEqual([r["component_peak"] for r in span],[410448,1153264,4024560,4024560,4024560])
        self.assertIsNone(span[0]["subtotal"])
        self.assertEqual([r["total_seeks"] for r in span],[570131]+[1287964]*4)
        self.assertEqual(checks.hierarchy(179616),22816)

    def test_clock_and_ratio(self):
        d=metrics.distribution(list(range(18,0,-1)))
        self.assertEqual((d["p50"],d["p95"],d["p99"]),(9,18,18))
        r=metrics.ratio([1,4,2]*6,[2]*18)
        self.assertEqual((r["geometric_ratio"],r["faster"],r["ties"],r["slower"]),(1,6,6,6))
        self.assertEqual(r["slower_blocks"],[2,5,8,11,14,17])
        ti=[r for r in self.data["pairs"] if r["arm"]=="T" and r["denominator"]=="I" and r["field"]=="native_ns"]
        self.assertEqual([r["slower"] for r in ti],[9,10,9,9])

    def test_schema(self):
        raw=(checks.HERE/"data"/"workers.tsv").read_bytes()
        for broken in (raw[:-1],raw.replace(b"\t1\t",b"\t01\t",1),raw.replace(b"unit",b"bad",1)):
            with self.assertRaises(ValueError):
                list(checks.decode("workers",broken))

    def test_charts(self):
        for label in ("budget","rust","http"):
            root=ElementTree.parse(checks.HERE/(label+".svg")).getroot()
            self.assertEqual(root.get("role"),"img")
            self.assertFalse(any(e.tag.endswith(("script","image","foreignObject")) for e in root.iter()))
            if label!="budget":
                points=[e for e in root.iter() if e.tag.endswith("circle")]
                self.assertEqual(len(points),7*18*2)


if __name__=="__main__":
    unittest.main()
