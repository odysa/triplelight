"""Offline checks use no engine, snapshot, launch, machine metadata or scratch files."""

import base64
from collections import Counter
import copy
import gzip
from io import BytesIO
from itertools import permutations
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import capacity
import evidence
import geometry
import pins
import protocol as p
import run


JOBS = p.schedule()
ROOT = Path("/fixtures/sipcross454-raw")
PROGRAM = "/fixtures/sipcross454-build/"+pins.BINARY
STUB = dict(root=str(ROOT), base="/fixtures/sip203/base", build=dict(program=dict(path=PROGRAM)))
SEAL = p.file_hash(p.HERE/"SHA256SUMS")


def encode(data):
    return base64.b64encode(data).decode("ascii")


def reply(case):
    doc = dict(head=dict(vars=p.FIELDS), results=dict(bindings=p.oracle(case)))
    return p.wire(doc)


def marker(item):
    policy = {"O": "off", "F": "fence"}[item["choice"]]
    name = item["case"]
    zeros = [0]*6
    if name == "types3":
        route, shape = "absent", zeros
    elif policy == "off":
        route, shape = "off", zeros
    elif name == "types4":
        route, shape = "accepted", [6, 0, 3443, 1091, 2352, 176]
    else:
        route, shape = "declined", [0, 6, 0, 0, 0, 0]
    nums = [0 if name == "types3" else 6]*3 + shape + [0]
    marker = f"merge_sip_v1 entry=query request={policy} effective={policy} status=ok route={route}"
    marker += "".join(f" {k}={n}" for k, n in zip(p.COUNTERS, nums, strict=True))
    cache = [[0]*5 for _ in range(9)]
    cache[2] = [13, 2, 2, 3000, 0]
    return (marker+"\ncache454 "+str(cache)+"\n").encode()


def fake(job):
    slot = job["slot"]
    scratch = str(evidence.folder(ROOT, job)/"scratch")
    launch = p.expected_launch(job, PROGRAM, STUB["base"], scratch, None)
    t = 1000+slot*100000
    rec = dict(slot=slot, launch=launch, exit=0, ready_end=0, rss=65536,
               user_us=10, kernel_us=5, start=t, ready_ns=t+10, end=t+90000,
               ready=encode(b"ready 101277080 sipcross454-v1\n"), calls=[])
    log = b""
    for i, item in enumerate(job["turns"]):
        case = item["case"]
        if job["trace"]:
            log += marker(item)
        n = 1000
        if item["role"] == "target":
            if job["panel"] == "active" and job["arm"][0] == "F":
                n = 1300
            if item["choice"] == "F":
                n = n*105//100
        t0 = t+100+i*20000
        status = dict(status="ok", wall_ns=n+50, ids_ns=n, id_rows=len(p.oracle(case)), start=1)
        rec["calls"].append(dict(**item, begin=t0, end=t0+n+100,
                                 sent=p.sha(p.frame(item)), stderr_end=len(log),
                                 body=encode(reply(case)), result=status))
    rec["log_sha"] = p.sha(log)
    return rec, log


class Assignment(unittest.TestCase):
    def test_kit(self):
        pins.seal(SEAL)
        self.assertRaises(ValueError, pins.seal, "0"*64)
        self.assertRaises(ValueError, pins.parse, ("a"*64+"  dup\n")*2)
        original = pins.members(p.HERE/"source.sha256")
        for rel in ("Cargo.lock", "src/memory.rs"):
            self.assertEqual(p.file_hash(p.HERE/"native"/rel), original["bench/vldb/wdbench/"+rel])
        for rel in ("worker.py", "framed.py"):
            self.assertEqual(p.file_hash(p.HERE/"driver"/rel), original["bench/vldb/wdbench/"+rel])

    def test_native_patch(self):
        # Recover both upstream files strictly in memory from the private patch.
        original = pins.members(p.HERE/"source.sha256")
        paths = []
        patch_text = gzip.decompress((p.HERE/"native.patch.gz").read_bytes()).decode("utf-8")
        for part in patch_text.split("--- a/")[1:]:
            rel = part.splitlines()[0]
            paths.append(rel)
            current = (p.HERE/"native"/rel).read_text().splitlines(keepends=True)
            previous, offset = [], 0
            pieces = part.split("\n@@ ")[1:]
            for i, chunk in enumerate(pieces):
                if i+1 < len(pieces):
                    chunk += "\n"
                hdr, body = chunk.split("\n", 1)
                row = int(hdr.split("+")[1].split(",")[0])-1
                previous.extend(current[offset:row])
                offset = row
                for line in body.splitlines(keepends=True):
                    if line[0] != "-":
                        self.assertEqual(current[offset], line[1:])
                        offset += 1
                    if line[0] != "+":
                        previous.append(line[1:])
            previous.extend(current[offset:])
            restored = "".join(previous).encode()
            self.assertEqual(p.sha(restored), original["bench/vldb/wdbench/"+rel])
        self.assertEqual(paths, ["Cargo.toml", "src/main.rs"])

    def test_positions_and_transitions(self):
        self.assertEqual(list(range(288)), [j["slot"] for j in JOBS])
        timed = [j for j in JOBS if not j["trace"]]
        self.assertEqual(len(timed), 256)
        self.assertEqual(sum(len(j["turns"]) for j in timed), 768)
        for phase in ("before", "after"):
            diag = [j for j in JOBS if j["phase"] == phase]
            self.assertEqual(len(diag), 16)
            self.assertEqual(sum(len(j["turns"]) for j in diag), 48)
            self.assertTrue(all(j["trace"] for j in diag))
        edges, panel_edges, ranks = Counter(), Counter(), Counter()
        for b in range(16):
            group = [j for j in timed if j["block"] == b]
            panels = [j["panel"] for j in group[::4]]
            self.assertCountEqual(panels, p.PANELS)
            panel_edges.update(zip(panels, panels[1:]))
            for i, j in enumerate(group):
                self.assertEqual(panels[i//4], j["panel"])
                ranks[j["panel"], j["arm"], i] += 1
                if i % 4:
                    edges[j["panel"], group[i-1]["arm"], j["arm"]] += 1
        self.assertEqual(set(ranks.values()), {1})
        self.assertEqual(len(ranks), 256)
        self.assertEqual(panel_edges, Counter({edge: 4 for edge in permutations(p.PANELS, 2)}))
        self.assertEqual(edges, Counter({(k, *e): 4 for k in p.PANELS for e in permutations(p.ARMS, 2)}))

    def test_real_and_sham_policies(self):
        for job in JOBS:
            a, b = job["arm"]
            turns = job["turns"]
            self.assertEqual("".join(item["choice"] for item in turns),
                             {"active": a, "bypass": a, "prewarm": "O"+a, "fresh": ""}[job["panel"]]+2*b)
            self.assertEqual([item["case"] for item in turns],
                             {"active": ["types4"], "bypass": ["types3"],
                              "prewarm": ["feature7", "types4"], "fresh": []}[job["panel"]]
                             + ["feature7"]*2)
        for b in "OF":
            self.assertEqual(p.runs("fresh", "O"+b), p.runs("fresh", "F"+b))

    def test_protocol_and_isolation(self):
        for job in (JOBS[1], JOBS[17]):
            rec, log = fake(job)
            self.assertEqual(evidence.inspect(STUB, job, rec, log)["errors"], [])
            base, launch = STUB["base"], rec["launch"]
            scratch = launch["env"]["TRIPLELIGHT_SCRATCH_DIR"]
            start = run.Session("ids", PROGRAM, p.options(job, base), scratch)
            guard = run.LaunchGuard()
            out = {}
            guard.active = (start, out, job)
            def launch_fake(argv, stdin, stdout, stderr, env):
                guard("subprocess.Popen", (argv[0], argv, None, env))
                return SimpleNamespace(stdout=BytesIO(b"ready 101277080 sipcross454-v1\n"),
                                       poll=lambda: None)
            with patch.object(run.subprocess, "Popen", side_effect=launch_fake):
                start.start(environment=dict(p.BASE_ENV, TL_PHYSICAL="wrong", TRIPLELIGHT_MERGE_SIP="fence"),
                            stderr=None)
                self.assertRaises(ValueError, start.start, environment=p.BASE_ENV, stderr=None)
            self.assertEqual(out["launch"], launch)
            self.assertFalse(any(s.startswith("--merge") for s in launch["argv"]))
            for name in (p.TRACE, p.CACHE):
                self.assertEqual(launch["env"].get(name), "1" if job["trace"] else None)
            turn = job["turns"][0]
            child = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(b"ok 5 1 2\n{}"))
            run.worker.embedded(child, p.frame(turn), 10)
            self.assertEqual(child.stdin.getvalue(), (turn["choice"]+"\t").encode()+p.query(turn["case"])+b"\n")


class Grading(unittest.TestCase):
    def test_independent_answers(self):
        self.assertEqual(p.counts("feature7"), {"CA": (22000, 275), "US": (22000, 275)})
        for name in p.CASES:
            body = reply(name)
            self.assertEqual(p.grade(name, body)["ordered"], p.references()[name]["ordered"])
            for mutation in ("duplicate", "reverse", "datatype", "uri"):
                doc = p.decode(body)
                rows = doc["results"]["bindings"]
                if mutation == "duplicate":
                    rows.append(rows[-1])
                if mutation == "reverse":
                    rows.reverse()
                if mutation == "datatype":
                    rows[0]["products"]["datatype"] += "x"
                if mutation == "uri":
                    rows[0]["country"]["value"] += "x"
                self.assertRaises(ValueError, p.grade, name, p.wire(doc))
        self.assertRaises(ValueError, p.decode, b'{"head":1,"head":2}')

    def test_policy_cache_and_geometry(self):
        for job in JOBS[:16]:
            rec, log = fake(job)
            self.assertEqual(evidence.inspect(STUB, job, rec, log)["errors"], [])
        job = JOBS[2]
        turn = job["turns"][0]
        raw = marker(turn)
        for old, new in ((b"fence", b"off"), (b"accepted", b"declined"), (b"3443", b"3444"),
                         (b"13,", b"true,"), (b"13,", b"-1,"), (b"13,", b"0, 1,"),
                         (b"13,", b"18446744073709551616,"), (b"13,", b"1.0,"),
                         (b"cache454", b"cache455")):
            self.assertRaises(ValueError, p.observe, job, turn, raw.replace(old, new, 1))
        for bad in (b"", raw+b"\n", raw+raw, raw.split(b"cache454")[0]):
            self.assertRaises(ValueError, p.observe, job, turn, bad)
        self.assertRaises(ValueError, p.observe, JOBS[16], turn, raw)

    def test_receipt_mutations(self):
        job = JOBS[3]
        for change in ("frame", "choice", "response", "time", "count", "missing", "overlap",
                       "restart", "boot", "extra", "env", "exit", "timeout", "rss", "stderr"):
            rec, log = fake(job)
            call = rec["calls"][1]
            if change == "frame": call["sent"] = p.sha(p.query(call["case"]))
            if change == "choice": call["choice"] = "F"
            if change == "response": call["body"] = encode(reply("types4"))
            if change == "time": call["result"]["ids_ns"] = 0
            if change == "count": call["result"]["id_rows"] = 3
            if change == "missing": rec["calls"].pop()
            if change == "overlap": call["begin"] = rec["calls"][0]["begin"]
            if change == "restart": call["result"]["start"] = 2
            if change == "boot": rec["ready"] = encode(b"ready 101277080\n")
            if change == "extra": log += b"\n"
            if change == "env": rec["launch"]["env"]["TL_PHYSICAL"] = "x"
            if change == "exit": rec["exit"] = 9
            if change == "timeout": call["result"]["status"] = "timeout"
            if change == "rss": rec["rss"] = 0
            if change == "stderr": call["stderr_end"] += 1
            self.assertTrue(evidence.inspect(STUB, job, rec, log)["errors"], change)

    def test_effects(self):
        values = audit.factorial(dict(OO=1000, OF=1050, FO=1300, FF=1365))
        self.assertAlmostEqual(values["prior"], 1.3)
        self.assertAlmostEqual(values["current"], 1.05)
        self.assertAlmostEqual(values["interaction"], 1)
        self.assertAlmostEqual(values["diagonal"], 1.365)
        self.assertEqual(audit.factorial(dict(OO=2, OF=2, FO=2, FF=3))["interaction"], 1.5)
        self.assertRaises(ValueError, audit.compare, [])
        self.assertRaises(ValueError, audit.summarize, [1]*15)



def fake_plan(predicted, cache=256):
    hashes = dict.fromkeys(pins.FILES, "0"*64)
    hashes.update({"tree": p.sha((pins.TREE+"\n").encode()), "kit": p.sha((SEAL+"\n").encode()),
                   "test.rc": p.sha(b"0\n"), "build.rc": p.sha(b"0\n")})
    text = "".join(f"{v}  {k}\n" for k, v in sorted(hashes.items()))
    build = dict(pin=p.sha(text.encode()), entries=text, directory="/fixtures/sipcross454-build",
                 program=dict(path=PROGRAM, sha=hashes[pins.BINARY]))
    return dict(version=pins.VERSION, kit=SEAL, tree=pins.TREE, prior_report=pins.REPORT,
                root=str(ROOT), base=STUB["base"], snapshot=p.decode((p.HERE/"base.json").read_bytes()),
                limits=dict(p.LIMITS, cache_mb=cache), session_s=pins.BUDGET, env=p.BASE_ENV,
                host=dict(boot="abc"), build=build, queries=p.references(), study=p.study(cache),
                predicted=predicted, jobs=p.schedule(cache))


def fake_attempt(reg, fail=False):
    files = {}
    def put(name, obj):
        files[ROOT/name] = p.wire(obj)
        return p.sha(files[ROOT/name])
    pin = put("plan.json", reg)
    start = put("begin.json", dict(reg=pin, tick=1, boot="abc", exclusive=True))
    ledger = []
    for job in reg["jobs"]:
        index = job["slot"]
        if fail and index > 0:
            ledger.append(p.wire(dict(slot=index, blocked="worker failure")))
            continue
        rec, log = fake(job)
        errors = []
        if fail:
            rec["calls"][0]["sent"] = "0"*64
            errors.append("0 response wrong request")
        folder = evidence.folder(ROOT, job)
        digest = put(folder/"worker.json", rec)
        files[folder/"stderr"] = log
        ledger.append(p.wire(dict(slot=index, errors=errors, receipt=digest)))
    files[ROOT/"index.jsonl"] = b"".join(ledger)
    close = put("close.json", dict(reg=pin, begin=start, boot="abc", tick=30000000,
                                  drift=None, ledger=p.sha(files[ROOT/"index.jsonl"])))
    return files, pin, close


def replay(files, pin, end):
    original = Path.read_bytes
    def read(path):
        if path.is_relative_to(ROOT):
            return files[path]
        if not path.is_relative_to(p.HERE):
            raise RuntimeError("offline boundary")
        return original(path)
    with patch.object(Path, "read_bytes", read):
        return audit.analyze(ROOT, pin, end)


class Replay(unittest.TestCase):
    def test_stopped(self):
        with patch.object(geometry, "verify", return_value={}):
            plan = fake_plan({})
            files, pin, end = fake_attempt(plan, fail=True)
            report, rows, pairs = replay(files, pin, end)
            self.assertFalse(report["valid"])
            self.assertEqual(len(rows), 864)
            self.assertFalse(any(row["credit_ns"] for row in rows))
            self.assertEqual(len(pairs), 0)
            self.assertEqual(rows[3]["worker"], "worker failure")
            self.assertRaises(ValueError, replay, files, "0"*64, end)
            self.assertRaises(ValueError, replay, files, pin, "0"*64)
            files[ROOT/"index.jsonl"] += b"\n"
            self.assertRaises(ValueError, replay, files, pin, end)
            for key, value in (("arm", "FF"), ("trace", False), ("slot", True), ("cache_mb", 128)):
                broken = copy.deepcopy(plan)
                broken["jobs"][0][key] = value
                self.assertRaises(ValueError, pins.verify, broken)

    def test_diagnostic_only(self):
        for bad in (127, 257, 385, None, 256.0, "384", True):
            self.assertRaises(ValueError, p.schedule, bad)
        with patch.object(geometry, "verify", return_value={}):
            for capacity in (128, 384):
                diag = fake_plan({}, cache=capacity)
                self.assertEqual(diag["study"], "diagnostic")
                self.assertEqual(len(diag["jobs"]), 32)
                for old, new in zip((j for j in JOBS if j["trace"]), diag["jobs"], strict=True):
                    self.assertEqual(dict(old, slot=new["slot"], cache_mb=capacity), new)
                    self.assertEqual(p.options(new, "/unused").cache_mb, capacity)
                files, pin, end = fake_attempt(diag)
                report, rows, pairs = replay(files, pin, end)
                self.assertTrue(report["valid"])
                self.assertTrue(all(r["cache_mb"] == capacity for r in rows))
                self.assertEqual(len(report["diagnostics"]), 120)
                self.assertEqual(len(rows), 96)
                self.assertEqual(pairs, [])
                self.assertNotIn("contrasts", report)
                self.assertFalse(any(row["credit_ns"] for row in rows))
                broken = dict(JOBS[16], cache_mb=capacity)
                self.assertRaises(ValueError, p.options, broken, "/unused")
                self.assertRaises(ValueError, pins.verify, dict(diag, study="primary"))
                self.assertRaises(ValueError, pins.verify, dict(diag, jobs=JOBS))

    def test_capacity_join(self):
        plans = {}
        for i, cache in enumerate((256, 128, 384)):
            plan = fake_plan({}, cache)
            rows = []
            for job in plan["jobs"]:
                if not job["trace"]:
                    continue
                rec, log = fake(job)
                verdict = evidence.inspect(plan, job, rec, log)
                self.assertFalse(verdict["errors"])
                audit.append_slots(rows, job, "verified", verdict)
            report = dict(cache_mb=cache, study=plan["study"], valid=True, plan="a", close="b",
                          diagnostics=audit.diagnostic_pairs(rows))
            plans[cache] = (plan, report, 10*i+1, 10*i+9)
        plans[128][1]["diagnostics"][0]["FO"] += 99
        names, joined = capacity.compare(plans)
        self.assertEqual([n["cache_mb"] for n in names], [256, 128, 384])
        self.assertEqual(len(joined), 450)
        self.assertEqual(sum(r["differs_from_other_sweep"] for r in joined), 4)
        self.assertEqual(sum(r["prior_if_off"] for r in joined), 198)
        self.assertRaises(ValueError, capacity.compare, {128: plans[128]})
        self.assertRaises(ValueError, capacity.compare,
                          {**plans, 128: (*plans[128][:2], 5, 13)})
        plans[128][0]["host"] = dict(boot="other")
        self.assertRaises(ValueError, capacity.compare, plans)

    def test_closed(self):
        plan = fake_plan(geometry.verify())
        files, pin, end = fake_attempt(plan)
        report, rows, pairs = replay(files, pin, end)
        self.assertTrue(report["valid"])
        self.assertEqual(len(pairs), 240)
        self.assertEqual(len(report["diagnostics"]), 120)
        self.assertEqual(sum(row["credit_ns"] != "" for row in rows), 768)
        self.assertTrue(all((row["phase"] == "timed") == (row["pso_reads"] == "") for row in rows))
        active = {r["effect"]: r for r in report["contrasts"]
                  if r["panel"] == "active" and r["measure"] == "target"}
        self.assertAlmostEqual(active["prior"]["ratio"], 1.30)
        self.assertAlmostEqual(active["current"]["ratio"], 1.05)
        self.assertEqual(active["prior"]["losses"], 16)
        self.assertAlmostEqual(active["interaction"]["ratio"], 1.0)
        self.assertTrue(all(abs(c["ratio"]-1.30) < 1e-9 for c in report["controls"]
                            if c["effect"] == "prior"))
        files[evidence.folder(ROOT, JOBS[0])/"stderr"] += b"extra"
        self.assertRaises(ValueError, replay, files, pin, end)


if __name__ == "__main__":
    unittest.main(verbosity=2)
