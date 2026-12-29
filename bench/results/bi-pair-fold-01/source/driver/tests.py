"""Offline protocol fixtures and adversarial checks. No process or network access."""
from collections import Counter
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
import collect
import events as e
import oracle as o
import protocol as p


def trial(job, key, slot, turn):
    """Synthesize a strict positive trace and both negative guard classes."""
    if job["phase"] == "timed":
        return []
    if key in (p.Q1,p.Q4):
        return ["plan_trace strategy=planner patterns=3 in=1 out=10 us=1"]
    k,v,n,charge = e.LAYOUT[job["suite"]]
    first = (slot,turn)==(0,0)
    second = (slot,turn)==(1,0)
    status = "seen" if first else "ready" if second else "hit"
    large = job["suite"]=="bi11"
    notes = []
    for x in (k,v):
        state = "rejected" if large and not first and x==k else status
        notes.append(f"column_cache status={state} predicate={x} bytes=0 resident=0 rows=0 reason=test")
    pair = p.ARM[job["arm"]] if key not in p.BYPASS else None
    marker = ""
    strategy = "dense" if first or large else "columns"
    if pair:
        reason = "first" if first else "pair" if second else "resident"
        size = 0 if first else charge
        notes.append(f"pair_cache status={status} key={k} value={v} bytes={size} resident={size} rows={0 if first else n} reason={reason}")
        if not first:
            strategy = "pair"
            flag = pair=="prefix" and (large or key in ("key_asc","key_desc","missing"))
            marker = " pair_guard=iri pair_mode="+pair+" iri_prefix="+str(flag).lower()
    count = 13 if key=="key_asc" else 10
    notes.append(f"plan_trace strategy=shared-count-join-{strategy}-ranked patterns=2 in=1 out={count} us=10"+marker)
    return notes


class Cases(unittest.TestCase):
    def test_truth(self):
        data = p.references()
        self.assertEqual(o.q3_oracle(11)["primary_tie_count"],293333)
        self.assertNotEqual(data["bi11"][p.Q4]["typed_sha256"],p.DATABASES["bi11"]["prior_q4"])
        self.assertEqual(data["bsbm"]["tie_limit"]["typed_sha256"],
                         "fb93a8a32d2fced5ac02eb4929fb8831b2a3d225a298d63003cb70f277f9516d")
        names,rows = o.decode(o.jena("bi11",p.Q3))
        expected = data["bi11"][p.Q3]["typed_sha256"]
        self.assertNotEqual(o.signature(names,rows[::-1]),expected)
        rows[0]["ratio"]["value"] = "1.00"
        self.assertNotEqual(o.signature(names,rows),expected)
        with self.assertRaises(ValueError):
            o.decode(b'{"head": {}, "head":{}}')

    def test_schedule(self):
        jobs=list(p.jobs())
        self.assertEqual(len(jobs),len({j["name"] for j in jobs}))
        self.assertEqual(sum(len(p.calls(j)) for j in jobs if j["phase"]!="timed"),384)
        self.assertEqual(sum(len(p.calls(j)) for j in jobs if j["phase"]=="timed"),1024)
        for suite in p.DATABASES:
            for api in p.APIS:
                by = [j for j in jobs if j["api"]==api and j["suite"]==suite]
                rows = ["".join(j["arm"] for j in by if j["block"]==i) for i in range(1,5)]
                self.assertEqual(len(set(rows)),4)
                self.assertEqual(rows[:2],[row[::-1] for row in rows[2:]])
                self.assertTrue(all(set(col)==set(p.ARM) for col in zip(*rows)))
                self.assertEqual(Counter((x,y) for row in rows for x,y in zip(row,row[1:])),
                                 Counter((x,y) for x in p.ARM for y in p.ARM if x!=y))
                for arm in p.ARM:
                    starts = [j for j in by if j["arm"]==arm and j["block"]]
                    self.assertEqual([j["opening"] for j in starts],["fresh","reopen"]*2)
                    self.assertEqual(len({j["store"] for j in starts}),2)
                    self.assertEqual(starts[0]["store"],starts[1]["store"])

    def test_all_traces(self):
        for job in p.jobs():
            for slot,turn,key in p.calls(job):
                notes = trial(job,key,slot,turn)
                e.route(job,slot,turn,key,notes)
                if job["phase"]=="timed":
                    with self.assertRaises(ValueError):
                        e.route(job,slot,turn,key,["plan_trace "])
                elif job["arm"] in ("J","P") and key == p.Q3 and slot:
                    for old,new in (("pair_guard=iri","pair_guard=literal"),
                                    ("iri_prefix=", "unknown="),("pair_cache ", "column_cache "),
                                    (" rows=", " rows=5"),(" bytes=", " bytes=8"),
                                    ("pair_mode=", "pair_mode=x")):
                        with self.assertRaises(ValueError):
                            e.route(job,slot,turn,key,[s.replace(old,new) for s in notes])

    def test_diagnostic_and_mutations(self):
        job = dict(api="ids",suite="bi11",arm="P",phase="replica",name="x",store="store",
                   opening="fresh",block=0,position=1)
        plan = dict(work="/x",kit_path="/kit",trial=dict(ids=dict(file="/trial")),
                    references=p.references())
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            (d/"answers").mkdir()
            p.write(d/"launch.json",p.command(plan,job,None))
            p.write(d/"exit.json",dict(start_ns=100, exit_ns=50000000,rc=0,forced=False,pid=38,
                                      rss_bytes=1000,before=None,after=dict(bytes=100,payload="a"*64)))
            lines = ["open and statistics in 23.3ms"]
            for i,t,key in p.calls(job):
                lines.extend(trial(job,key,i,t))
                lines.append(f"{i} {t} 10 8 2")
                (d/"answers"/f"{i}-{t}.json").write_bytes(o.jena("bi11",key))
            stream = d/"stream"
            stream.write_text("\n".join(lines)+"\n")
            self.assertTrue(audit.audit(plan,job,d)["qualified"])
            (d/"answers/7-0.json").write_bytes((p.HERE/"prior-q4.json").read_bytes())
            result = audit.audit(plan,job,d)
            self.assertEqual(result["samples"][7]["status"],"historical_q4")
            self.assertNotIn("all_ns",audit.metrics(result))
            self.assertNotIn("first_q4_ns",audit.metrics(result))
            (d/"answers/1-0.json").write_bytes(o.jena("bi11",p.Q1))
            self.assertFalse(audit.audit(plan,job,d)["qualified"])
            (d/"answers/1-0.json").write_bytes(o.jena("bi11",p.Q3))
            stream.write_text("\n".join(lines[:-1]))
            self.assertEqual(audit.audit(plan,job,d)["samples"][-1]["status"],"unverified")
            stream.write_text("\n".join(lines).replace("pair_mode=prefix","pair_mode=projection"))
            self.assertFalse(audit.audit(plan,job,d)["qualified"])

    def test_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            file = store / "stats-0.v1"
            payload = b"test"
            key = bytes.fromhex(p.DATABASES["bsbm"]["base"]["MANIFEST"]["sha"])
            raw = (b"TLSIDE01"+bytes(8)+key+len(payload).to_bytes(8,"little")
                   +p.sha256(payload).digest()+payload)
            file.write_bytes(raw)
            info = collect.sidecar(store,"bsbm")
            self.assertEqual(info["bytes"], len(raw))
            for bad in [raw[:-1], raw[:60]+b"x"+raw[61:],raw[:8]+b"1"+raw[9:]]:
                file.write_bytes(bad)
                with self.assertRaises(ValueError):
                    collect.sidecar(store,"bsbm")

    def test_disjoint_effects(self):
        sessions=[]
        for j in p.jobs():
            if j["phase"]!="timed":
                continue
            ns = dict(S=100,O=100,J=50,P=25)[j["arm"]]
            samples=[dict(key=q,turn=t,status="historical_q4" if q==p.Q4 else "exact",ns=ns)
                     for i,t,q in p.calls(j)]
            end = dict(start_ns=10,ready_ns=100,exit_ns=10000,rss_bytes=1000)
            sessions.append(dict(job=j,end=end,engine_open_ns=10,samples=samples))
        panels = audit.effects(dict(qualified=True,sessions=sessions))
        self.assertEqual(len(panels),8)
        for v in panels.values():
            self.assertEqual(v["ratios"]["O_over_P"]["first_q3_through6_ns"]["ratios"],[4,4])
            self.assertNotIn("repeat_q4_ns",v["ratios"]["S_over_P"])
        with self.assertRaises(ValueError):
            audit.effects(dict(qualified=True,sessions=sessions[:-1]))
        with self.assertRaises(ValueError):
            audit.effects(dict(qualified=False,sessions=sessions))


if __name__=="__main__":
    unittest.main()
