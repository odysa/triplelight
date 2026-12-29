"""Offline protocol fixtures and adversarial checks. No process or network access."""
from collections import Counter
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit
import collect
import events as e
import oracle as o
import protocol as p
import study


def trial(job, key, slot, turn):
    """Synthesize the diagnostic log with a separate arm/scale decision table."""
    if job["phase"] == "timed":
        return []
    k,v,n,charge = e.LAYOUT[job["suite"]]
    first = (slot,turn)==(0,0)
    second = (slot,turn)==(1,0)
    status = "seen" if first else "ready" if second else "hit"
    large = job["suite"]=="bi11"
    def column(p, state, size, resident, rows, reason):
        return f"column_cache status={state} predicate={p} bytes={size} resident={resident} rows={rows} reason={reason}"
    def plan(strategy, count, out):
        return f"plan_trace strategy={strategy} patterns={count} in=1 out={out} us=10"
    def seen(p, cost=0):
        return column(p,"seen",0,cost,0,"first")
    cache = 70_402_696 if large else 13_442_704
    if first:
        notes = [seen(k),seen(v)]
    else:
        why = "direct" if second else "resident"
        if large:
            left = column(k,"rejected",0,0 if second else cache,n,"encoding" if second else "cached")
        else:
            left = column(k,status,7_040_008,7_040_008 if second else cache,n,why)
        notes = [left,column(v,status,4*n+2696,cache,n,why)]
    if key == p.Q1:
        if not turn:
            other = seen(v+1,cache)
        elif large:
            other = column(v+1,"budget",0,cache,n,"probation")
        else:
            other = column(v+1,"ready",6_480_008,19_922_712,n,"direct")
        return [notes[0], other, plan("factorized-tree",7,80)]
    if key == p.Q4:
        if large:
            other = column(k-2,"cap",0,cache,2_596_000,"work") if turn else seen(k-2,cache)
            return [other, plan("greedy",2,32450), plan("planner",3,110000)]
        other = column(k-5,"ready",3_207_608,23_130_320,800_000,"direct") if turn else seen(k-5,cache)
        return [plan("greedy",2,2950), other, plan("greedy",3,10000)]
    marker = ""
    strategy = "dense" if first or large else "columns"
    if job["arm"] in ("A","J") and key not in ("tie_limit","error_limit"):
        if job["arm"] == "A" and strategy == "columns":
            marker = " pair_gate=columns"
        else:
            why = "first" if first else "pair" if second else "resident"
            size = 0 if first else charge
            total = 0 if first else size + cache
            notes.append(f"pair_cache status={status} key={k} value={v} bytes={size} resident={total} rows={0 if first else n} reason={why}")
            if not first:
                strategy = "pair"
                mode = "adaptive" if job["arm"]=="A" else "projection"
                marker = f" pair_guard=iri pair_mode={mode} iri_prefix=false"
    notes.append(plan(f"shared-count-join-{strategy}-ranked",2,13 if key=="key_asc" else 10)+marker)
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

    def test_guard_order_and_overlap(self):
        # Independent short witnesses: direct enumeration inside decimal
        # prefix 1000 for dense ID ties, lexical names and descending keys.
        n = 880_000
        def selected(key):
            from itertools import islice
            return list(islice((x for x in p.products(n,key) if x % 3 == 1),13))
        dense = sorted([10_000, *range(100_000, 100_050)],key=lambda x:f"{x}>")
        for k in p.BYPASS:
            self.assertEqual(selected(k),[x for x in dense if x%3 == 1][:13])
        self.assertEqual(selected("key_asc")[3:], [1000,10000,100000,100003,100006,
                                                  100009,100012,100015,100018,100021])
        self.assertEqual(selected("key_desc")[:10],list(range(99997,99969,-3)))
        for x in range(12):
            periods = [((x + t*n) + t*5) % 12 for t in range(20)]
            lhs = sum(i in (3,4) for i in periods)
            rhs = sum(i in (1,2) for i in periods)
            self.assertEqual(lhs>0 and rhs>0, x%3==1)
            if lhs and rhs:
                self.assertEqual((lhs,rhs),(5,5))
        for size in (1,12,137):
            self.assertEqual(list(p.decimal_order(size)),sorted(range(size),key=lambda x:f"{x}>"))
            self.assertEqual(list(p.decimal_order(size,descending=True)),
                             sorted(range(size),key=str,reverse=True))

    def test_selector_and_binary_bindings(self):
        plan = dict(stock={k:dict(file="stock"+k,sha=v) for k,v in p.STOCK.items()},
                    trial={k:dict(file="trial"+k,sha=p.sha256(k.encode()).hexdigest()) for k in p.APIS},
                    candidate=dict(patch_sha="3"*64,tree="4"*40), patch=dict(sha="3"*64),
                    work="/work", kit_path="/kit")
        study.bindings(plan)
        for job in p.jobs():
            cmd = p.command(plan,job,None if job["api"]=="ids" else 10001)
            self.assertEqual(cmd["argv"][0],("stock" if job["arm"]=="S" else "trial")+job["api"])
            self.assertEqual(cmd["env"].get("TL_PAIR_FOLD"),dict(J="projection",A="adaptive").get(job["arm"]))
            self.assertEqual("TRIPLELIGHT_TRACE_PLAN" in cmd["env"],job["phase"]!="timed")
        for entry, key in [(plan["candidate"], "tree"),(plan["patch"],"sha"),
                          (plan["stock"]["ids"],"sha")]:
            with patch.dict(entry,{key:"bad"}), self.assertRaises(ValueError):
                study.bindings(plan)

    def test_whole_diagnostic_gate(self):
        schedule = [j for j in p.jobs() if j["phase"]!="timed"]
        self.assertEqual(len(schedule),32)
        def synthetic(plan,job,folder):
            seq = schedule.index(job)
            end = dict(start_ns=seq*10+1,exit_ns=seq*10+9,after=None)
            samples = []
            for i,t,key in p.calls(job):
                historical = job["suite"]=="bi11" and key==p.Q4
                trace = e.route(job,i,t,key,trial(job,key,i,t))
                samples.append(dict(key=key,status="historical_q4" if historical else "exact",trace=trace))
            return dict(qualified=True,end=end,samples=samples)
        def review(edited):
            with patch.object(audit,"audit",edited):
                return audit.review(dict(schedule=schedule), Path("/unused"),False)
        result = review(synthetic)
        self.assertTrue(result["qualified"])
        self.assertFalse(result["strict"])
        self.assertEqual(result["statuses"],{"exact":496,"historical_q4":16})
        for api in ("ids","http"):
            for phase in ("replica","guard"):
                small = result["activations"][f"bsbm-{phase}-{api}-A"]
                large = result["activations"][f"bi11-{phase}-{api}-A"]
                self.assertEqual((small["pair"],small["columns_gate"]),({"seen":1},11))
                self.assertEqual((large["pair"],large["columns_gate"]),({"seen":1,"ready":1,"hit":10},0))
        def drift(*args):
            result = synthetic(*args)
            if args[1]["arm"]=="A":
                result["samples"][1]["trace"]["columns"][0]["rows"] += 1
                if args[1]["phase"]=="replica":
                    result["samples"][7]["status"]="exact"
            return result
        self.assertFalse(review(drift)["qualified"])

    def test_schedule(self):
        jobs=list(p.jobs())
        self.assertEqual(len(jobs),len({j["name"] for j in jobs}))
        self.assertEqual(sum(len(p.calls(j)) for j in jobs if j["phase"]!="timed"),512)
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
                else:
                    with self.assertRaises(ValueError):
                        e.route(job,slot,turn,key,notes + [notes[-1]])
                    for old,new in (("pair_guard=iri","pair_guard=literal"),
                                    ("iri_prefix=false", "iri_prefix=true"),
                                    ("pair_cache ", "column_cache "),(" rows=", " rows=5"),
                                    (" bytes=", " bytes=8"), (" resident=", " resident=3"),
                                    ("reason=", "reason=other"), ("pair_mode=", "pair_mode=x"),
                                    (" pair_gate=columns",""),("strategy=", "strategy=bogus-")):
                        bad = [s.replace(old,new) for s in notes]
                        if bad != notes:
                            with self.assertRaises(ValueError):
                                e.route(job,slot,turn,key,bad)
                    if key not in (p.Q1,p.Q4):
                        with self.assertRaises(ValueError):
                            e.route(job,slot,turn,key,[notes[1],notes[0],*notes[2:]])
                    if key in p.BYPASS:
                        with self.assertRaises(ValueError):
                            e.route(job,slot,turn,key,trial(job,p.Q3,slot,turn)[:-1]+[notes[-1]+" pair_gate=columns"])

    def test_wrong_route_rejected_even_with_adaptive_labels(self):
        for suite, wrong in [("bsbm","J"), ("bi11","O")]:
            job = dict(arm="A", suite=suite, phase="replica")
            traces = trial(dict(job,arm=wrong),p.Q3,1,0)
            forged = [line.replace("projection","adaptive") for line in traces]
            with self.assertRaises(ValueError):
                e.route(job,1,0,p.Q3,forged)
        bypass = dict(arm="A", suite="bi11", phase="guard")
        for name in p.BYPASS:
            with self.assertRaises(ValueError):
                e.route(bypass,3,0,name,trial(bypass,p.Q3,3,0))
        with self.assertRaises(ValueError):
            e.split(dict(api="ids"),b"pair_gate=columns\n")

    def test_diagnostic_and_mutations(self):
        job = dict(api="ids",suite="bi11",arm="A",phase="replica",name="x",store="store",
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
            stream.write_text("\n".join(lines).replace("pair_mode=adaptive","pair_mode=projection"))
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
            ns = dict(S=100,O=100,J=50,A=25)[j["arm"]]
            samples=[dict(key=q,turn=t,status="historical_q4" if q==p.Q4 else "exact",ns=ns)
                     for i,t,q in p.calls(j)]
            end = dict(start_ns=10,ready_ns=100,exit_ns=10000,rss_bytes=1000)
            sessions.append(dict(job=j,end=end,engine_open_ns=10,samples=samples))
        panels = audit.effects(dict(qualified=True,sessions=sessions))
        self.assertEqual(len(panels),8)
        for v in panels.values():
            self.assertEqual(v["ratios"]["O_over_A"]["first_q3_through6_ns"]["ratios"],[4,4])
            self.assertNotIn("repeat_q4_ns",v["ratios"]["S_over_A"])
        with self.assertRaises(ValueError):
            audit.effects(dict(qualified=True,sessions=sessions[:-1]))
        with self.assertRaises(ValueError):
            audit.effects(dict(qualified=False,sessions=sessions))


if __name__=="__main__":
    unittest.main()
