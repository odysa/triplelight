"""Synthetic-only tests. No engine, snapshots, network, host calls or real observations."""

from base64 import b64encode
from collections import Counter
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import evidence
import geometry
import pins
import protocol as p
import run

JOBS = p.schedule()


def sample(job, case):
    if not job["trace"]:
        return b""
    mode = p.POLICY[job["arm"]]
    entry = "json" if job["mode"] == "http" else "query"
    path = int(case in ("types4", "feature7"))
    if not path:
        route, a, d = "absent", 0, 0
    elif mode == "off":
        route, a, d = "off", 0, 0
    elif case == "types4":
        route, a, d = "accepted", 6, 0
    else:
        route, a, d = "declined", 0, 6
    scored = int(a > 0)
    return (f"merge_sip_v1 entry={entry} request={mode} effective={mode} status=ok route={route} "
            f"merges={path} pso={path} completed={path} accepted={a} declined={d} "
            f"considered={3443*scored} selected={1091*scored} skipped={2352*scored} "
            f"fence_hits={176*scored} incomplete=0\n").encode()


def body(case):
    return p.wire(dict(head=dict(vars=p.FIELDS), results=dict(bindings=p.oracle(case))))


def fake(reg, job):
    api = job["mode"]
    path = str(evidence.folder(Path(reg["root"]), job)/"scratch")
    port = 49991 if api == "http" else None
    command = p.expected_launch(job, pins.program(reg, job)["path"], reg["base"], path, port)
    if port:
        log = (f'opened disk snapshot {reg["base"]} in 0.11s\n'
               f'optimizer statistics: off\nserving SPARQL at http://127.0.0.1:{port}/sparql\n').encode()
        log += sample(job, "count")
        ready = p.wire(dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=dict(
            type="literal", value="101277080", datatype="http://www.w3.org/2001/XMLSchema#integer"))])))
    else:
        log, ready = b"", b"ready 101277080\n"
    start = 1000*(job["slot"]+1)
    rec = dict(slot=job["slot"], exit=-15 if port else 0, rss=10, start=start,
               ready_ns=start+1, ready_end=len(log), ready=b64encode(ready).decode(),
               calls=[], end=start+900, launch=command)
    for i, case in enumerate(job["cases"]):
        log += sample(job, case)
        vals = {"status": "ok", "start": 1, api+"_ns": 7, "wall_ns": 9}
        if not port:
            vals["id_rows" if api == "ids" else "owned_rows"] = len(p.oracle(case))
        rec["calls"].append(dict(case=case, sent=p.sha(p.query(case)), begin=start+10+100*i,
                                 end=start+22+100*i, stderr_end=len(log), result=vals,
                                 body=b64encode(body(case)).decode()))
    rec["log_sha"] = p.sha(log)
    return rec, log


def registration(root):
    builds = {name: dict(executables={mode: dict(path="/synthetic/"+name+"/"+mode)
                                     for mode in p.MODES}) for name in pins.ROLES}
    return dict(queries=p.references(), root=str(root), base="/synthetic/db", builds=builds,
                jobs=JOBS, host=dict(boot="synthetic"))


class Protocol(unittest.TestCase):
    def test_rank(self):
        for n in (1, 2, 9, 10, 11, 13, 87, 100, 101, 130, 1001):
            order = sorted(range(n), key=lambda i: str(i)+">")
            self.assertEqual([geometry.rank(i, n) for i in order], list(range(n)))

    def test_schedule(self):
        self.assertEqual(p.sha(p.wire(JOBS)),
                         "bd52a9ead2a095bd8d3dae7ac1f30524c4805d92db83d44bad654c945d7fe648")
        timed = JOBS[12:-12]
        self.assertEqual(len(timed), 144)
        for offset in range(12):
            self.assertEqual(len({(x["mode"], x["arm"]) for x in timed[offset::12]}), 12)
        switches = Counter()
        for block in range(12):
            group = timed[12*block:12*(block+1)]
            api = [j["mode"] for j in group[::4]]
            switches.update(zip(api, api[1:]))
        self.assertEqual(switches, Counter({seq: 4 for seq in permutations(p.MODES, 2)}))
        for api in p.MODES:
            group = [j for j in timed if j["mode"] == api]
            adj = Counter()
            for offset in range(0, 48, 4):
                row = group[offset:offset+4]
                self.assertEqual(len({tuple(x["cases"]) for x in row}), 1)
                arms = [x["arm"] for x in row]
                adj.update(zip(arms, arms[1:]))
                if offset % 8 == 0:
                    self.assertEqual(arms[::-1], [x["arm"] for x in group[offset+4:offset+8]])
            self.assertEqual(adj, Counter({seq: 3 for seq in permutations(p.ARMS, 2)}))
            for arm in p.ARMS:
                dist = Counter(tuple(x["cases"][:3]) for x in group if x["arm"] == arm)
                self.assertEqual(dist, Counter({seq: 2 for seq in permutations(p.CASES)}))

    def test_driver_clean_and_disabled(self):
        poison = {**p.BASE_ENV, "TL_MERGE_SIP": "fence", "TL_PHYSICAL": "sip=bitmap",
                  p.TRACE: "1", "TRIPLELIGHT_TRACE_PLAN": "1"}
        for j in JOBS:
            opts = p.options(j, "base")
            env = run.worker.worker_env(opts, poison)
            expected = {**p.BASE_ENV, **({p.TRACE: "1"} if j["trace"] else {})}
            self.assertEqual(env, expected)
            opts.trace_merge_sip = False
            self.assertEqual(run.worker.worker_env(opts, poison), p.BASE_ENV)
            del opts.trace_merge_sip
            self.assertEqual(run.worker.worker_env(opts, poison), p.BASE_ENV)
        for policy in (None, "bitmap", "auto"):
            with self.assertRaises(ValueError):
                run.worker.worker_env(SimpleNamespace(merge_sip=policy, trace_merge_sip=True), poison)

    def test_driver_transport_without_launch(self):
        class Sink:
            def __init__(self, cmd, **kw):
                self.args, self.env = cmd, kw["env"]
        class Probe(run.Session):
            def await_ready(self):
                pass
        with patch.object(run.worker.subprocess, "Popen", Sink), patch.object(
                run.worker.socket, "socket") as net:
            net.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 49991)
            for j in JOBS[:24]:
                w = Probe(j["mode"], "test", p.options(j, "base"), "private")
                w.start(environment=p.BASE_ENV)
                guard = run.LaunchGuard()
                receipt = {}
                guard.active = (w, receipt, j)
                guard("subprocess.Popen", ("test", w.proc.args, None, w.proc.env))
                self.assertEqual(receipt["launch"]["argv"], w.proc.args)
                guard.active = (w, {}, j)
                with self.assertRaises(ValueError):
                    guard("subprocess.Popen", ("test", w.proc.args, None,
                                               {**w.proc.env, "TL_MERGE_SIP": "fence"}))

    def test_negative_controls(self):
        j = JOBS[3]
        self.assertEqual(j["arm"], "F")
        acceptable = sample(j, "types4")
        for bad in (b"", acceptable*2, acceptable[:-1], acceptable.replace(b"fence", b"off"),
                    acceptable.replace(b"status=ok", b"status=error"),
                    acceptable.replace(b"accepted=6", b"accepted=0"),
                    acceptable.replace(b"completed=1", b"completed=0"),
                    acceptable.replace(b"skipped=2352", b"skipped=2353"),
                    acceptable.replace(b"hits=176", b"hits=0"),
                    acceptable.replace(b"merges=1", b"merges=01"),
                    sample(j, "feature7"), sample(j, "types3")):
            with self.assertRaises(ValueError):
                p.observe(j, "types4", bad)
        for key in p.CASES:
            with self.assertRaises(ValueError):
                p.observe(JOBS[0], key, sample(j, key))
            with self.assertRaises(ValueError):
                p.observe(JOBS[13], key, sample(j, key))

    def test_strict_bag_and_order(self):
        for key in p.CASES:
            good = body(key)
            data = p.decode(good)
            rows = data["results"]["bindings"]
            p.grade(key, good)
            for bad in (good.replace(b"integer", b"string"), good.replace(b'"uri"', b'"literal"'),
                        good.replace(b'"country":', b'"country":{},"country":'),
                        good.replace(b'"products"', b'"x"')):
                with self.assertRaises(ValueError):
                    p.grade(key, bad)
            for variant in (rows[::-1], rows[1:], [rows[0]] + rows[:-1]):
                data["results"]["bindings"] = variant
                with self.assertRaises(ValueError):
                    p.grade(key, p.wire(data))


    def test_evidence_and_drift(self):
        reg = registration(Path("/toy"))
        roster, slots = [], []
        for j in JOBS:
            rec, log = fake(reg, j)
            grade = evidence.inspect(reg, j, rec, log)
            self.assertEqual(grade["errors"], [])
            roster.append((j, grade))
            audit.append_slots(slots, j, "verified", grade)
        self.assertEqual(evidence.coherence(roster), [])
        self.assertEqual(len(slots), 1008)
        for row in slots:
            if row["phase"] == "timed":
                row["credit_ns"] = 8 if row["arm"] == "F" else 7
        contrasts, pairs, profiles = audit.compare(slots)
        self.assertEqual((len(contrasts), len(pairs), len(profiles)), (108, 1296, 24))
        self.assertEqual(contrasts[0]["slower"], 12)
        slots[72]["credit_ns"] = ""
        with self.assertRaises(ValueError):
            audit.compare(slots)
        roster[3][1]["details"][0]["route"]["merges"] += 1
        self.assertTrue(evidence.coherence(roster))

    def test_broken_boundaries(self):
        reg = registration(Path("/toy"))
        for i in (3, 7, 11, 18):
            j = JOBS[i]
            for fault in ("exit", "launch", "ready", "time", "cut", "log", "name", "body"):
                rec, log = fake(reg, j)
                first = rec["calls"][0]
                if fault == "exit":
                    rec["exit"] = 31
                if fault == "launch":
                    rec["launch"]["argv"].append("--merge-sip=off")
                if fault == "ready":
                    rec["ready"] = ""
                if fault == "time":
                    first["result"]["wall_ns"] = 1
                if fault == "cut":
                    rec["calls"].pop()
                if fault == "log":
                    log += b"unexpected\n"
                if fault == "name":
                    first["sent"] = "0"*64
                if fault == "body":
                    first["body"] = ""
                self.assertTrue(evidence.inspect(reg, j, rec, log)["errors"], fault)


if __name__ == "__main__":
    unittest.main()
