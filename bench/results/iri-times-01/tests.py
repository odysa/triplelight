"""Tiny algebra, schedule, commitment and mutation checks. No captured data is created."""

import csv
import math
import statistics
from xml.etree import ElementTree
from copy import deepcopy
from fractions import Fraction
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import protocol as p
import tables
import routes


def mock():
    """One in-memory worker for validating input rejection, never an observation."""
    job = p.schedule("A",4)[0]
    body = p.engine_body(job["case"])
    worker = dict(**job,state="verified",open_ns=1,elapsed_ns=1000)
    calls = []
    for i,turn in enumerate(("first","repeat")):
        call = dict.fromkeys(c.CALL)
        call.update(**job,turn=turn,driver="ok",response="ok",begin_ns=10+100*i,end_ns=90+100*i,
                    ns=55,wall_ns=60,body_sha=p.sha(body),size=len(body))
        if job["mode"] != "http":
            call["native_rows"] = len(p.oracle(job["case"]))
        calls.append(call)
    return job,worker,calls


class Verify(unittest.TestCase):
    def test_assignment(self):
        for panel,blocks,stock in product(p.PANELS,p.BLOCKS,(False,True)):
            jobs = p.schedule(panel,blocks,stock)
            n = len(p.policies(panel,stock))*9
            self.assertEqual(len(jobs),n*(blocks+2))
            shape = lambda j:(j["mode"],j["case"],j["arm"])
            batches = [[shape(j) for j in jobs[k:k+n]] for k in range(0,len(jobs),n)]
            self.assertEqual(batches[0],batches[-1][::-1])
            for i in range(1,blocks+1,2):
                self.assertEqual(batches[i],batches[i+1][::-1])
                self.assertEqual(len(set(batches[i])),n)
        self.assertEqual(p.sha(p.wire(p.schedule("A",8,True))),
                         "23757843f00fdfed4f04cd561782fdecf45bbfba5c7f8bbb85231448a2975968")
        self.assertEqual(p.sha(p.wire(p.schedule("B",8))),
                         "7404a0d910ae808dbda130295c45783856c30c2d1d3fe93e11901bc5182a14fc")

    def test_all_answers(self):
        for q,ref in p.references().items():
            for body in (p.engine_body(q), p.jena_body(q)):
                self.assertEqual(p.grade(q,body)["ordered"],ref["ordered"])
                changed = p.decode(body)
                rows = changed["results"]["bindings"]
                rows.reverse()
                with self.assertRaises(ValueError):
                    p.grade(q,p.wire(changed))
                with self.assertRaises(ValueError):
                    p.grade(q,body.replace(b"integer",b"string"))

    def test_rejection(self):
        job,w,pair = mock()
        c.responses(job,w,pair)
        for key,bad in (("slot",500),("arm","off"),("case","never"),("turn","repeat"),
                        ("body_sha","0"*64),("size",0),("ns",61),("wall_ns",1),
                        ("begin_ns",90),("end_ns",999),("response","timeout"),("driver","timeout"),
                        ("aborted",1),("native_rows",999)):
            damaged = deepcopy(pair)
            damaged[0][key]=bad
            with self.assertRaises(ValueError, msg=key):
                c.responses(job,w,damaged)
        pair[0].update(driver="timeout",response="timeout")
        c.responses(job,dict(w,state="invalid"),pair)

    def test_tsv(self):
        _,_,pair=mock()
        raw=c.tsv(c.CALL,pair)
        self.assertEqual(c.parse(raw,c.CALL,2),pair)
        for bad in (raw[:-1],raw+b"\n",raw.replace(b"\t55\t",b"\t055\t")):
            with self.assertRaises(ValueError):
                c.parse(bad,c.CALL,2)

    def test_summary(self):
        x = tables.tails([1,2,3,7])
        self.assertEqual((x["rank50"],x["linear50"]),("2.000000","2.500000"))
        self.assertEqual((x["rank95"],x["rank99"]),("7.000000","7.000000"))
        self.assertEqual((x["linear95"],x["linear99"]),("6.400000","6.880000"))
        ratio = tables.compare([4,2],[2,4])
        self.assertEqual(ratio["gm"],"1.000000")
        self.assertEqual(ratio["slower"],1)
        self.assertEqual(tables.signed(Fraction(-15,7)),"-2.142857")


def rows(path):
    with path.open(encoding="ascii", newline="") as source:
        return list(csv.DictReader(source, delimiter="\t"))


@unittest.skipUnless((p.HERE/"panels.tsv").is_file(), "source-only template")
class Released(unittest.TestCase):
    def test_reported_effects(self):
        # Compute every GM and paired quantile independently from per-call clocks.
        for session in rows(p.HERE/"panels.tsv"):
            folder = p.HERE/session["panel"]
            if session["valid"] != "1":
                self.assertFalse((folder/"effects.tsv").exists())
                continue
            blocks = range(int(session["blocks"]))
            times = {}
            for record in rows(folder/"calls.tsv"):
                if record["phase"] != "timed":
                    continue
                for case in (record["case"], "sum"):
                    key = (record["mode"], record["turn"], case, record["arm"], int(record["block"]))
                    times[key] = times.get(key, 0) + int(record["ns"])
            for effect in rows(folder/"effects.tsv"):
                prefix = (effect["mode"], effect["turn"], effect["case"])
                x, y = ([times[prefix+(arm, b)] for b in blocks]
                        for arm in (effect["trial"], effect["control"]))
                ratios = [a/b for a,b in zip(x,y,strict=True)]
                self.assertAlmostEqual(statistics.geometric_mean(ratios), float(effect["gm"]), delta=5.1e-7)
                self.assertAlmostEqual(sum(x)/sum(y), float(effect["pooled"]), delta=5.1e-7)
                self.assertEqual(sum(t>1 for t in ratios), int(effect["slower"]))
                quantiles = statistics.quantiles(ratios, n=100, method="inclusive")
                for q in (50,95,99):
                    nearest = sorted(ratios)[math.ceil(q*len(ratios)/100)-1]
                    self.assertAlmostEqual(nearest, float(effect["rank"+str(q)]), delta=5.1e-7)
                    self.assertAlmostEqual(quantiles[q-1], float(effect["linear"+str(q)]), delta=5.1e-7)
                denom = sum(times[prefix[:2]+("sum",effect["control"],b)] for b in blocks)
                self.assertAlmostEqual(100*(sum(y)-sum(x))/denom, float(effect["saving_pp"]), delta=5.1e-7)

    def test_altered_envelope(self):
        for session in rows(p.HERE/"panels.tsv"):
            folder = p.HERE/session["panel"]
            reg = p.decode((folder/"registration.json").read_bytes())
            c.registration(reg)
            for k,bad in (("controls",{}),("schedule","f"*64),("queries","0"*64)):
                with self.assertRaises(ValueError):
                    c.registration(dict(reg, **{k:bad}))
            for w in rows(folder/"workers.tsv"):
                if w["state"] == "verified":
                    with self.assertRaises(ValueError):
                        c.check_ready(dict(w, ready_sha="0"*64))
                    break

    def test_cli_route_commitments(self):
        path = p.HERE/"routes.tsv"
        if not path.is_file():
            self.skipTest("no paired diagnostics")
        raw = path.read_bytes()
        routes.verify(raw)
        for before,after in ((b"7332",b"7333"),(b"cursor",b"merge"),(b"44000",b"44001")):
            with self.assertRaises(ValueError):
                routes.verify(raw.replace(before,after,1))
        chart = ElementTree.parse(p.HERE/"ratios.svg")
        svg = "{http://www.w3.org/2000/svg}"
        self.assertEqual(len(list(chart.iter(svg+"circle"))), 15*6+2)


if __name__ == "__main__":
    unittest.main()
