"""Small offline fixtures only. No host enrollment, engine, socket or dataset access."""

from base64 import b64decode, b64encode
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import evidence
import metrics
import pins
import protocol as p
import run


def registration(root, panel="A", blocks=4, stock=False):
    builds = {}
    for role in ("candidate", "stock") if stock else ("candidate",):
        directory = Path("/synthetic")/role
        release = directory/"target/release"
        files = {}
        entries = ""
        for mode, name in pins.PROGRAM.items():
            digest = p.sha((role+mode).encode())
            entries += f"{digest}  target/release/{name}\n"
            files[mode] = dict(path=str(release/name), sha=digest, stamp=[1]*5)
        builds[role] = dict(release=str(release), manifest=str(directory/"SHA256SUMS"),
                            pin=p.sha(entries.encode()), entries=entries, executables=files)
    return dict(root=str(root), base="/synthetic/store", kit=p.file_hash(p.HERE/"SHA256SUMS"),
                host=dict(boot="0"*64), builds=builds, snapshot=p.decode((p.HERE/"base.json").read_bytes()),
                **pins.protocol(panel, blocks, stock))


def sample(case):
    return p.wire(dict(head=dict(vars=p.FIELDS), results=dict(bindings=p.oracle(case))))


def fake(reg, job):
    mode, name = job["mode"], job["case"]
    port = 49991 if mode == "http" else None
    path = str(evidence.folder(Path(reg["root"]), job)/"scratch")
    program = pins.program(reg, job)
    launch = p.expected_launch(reg, job, program["path"], path, port)
    if port:
        log = (f'opened disk snapshot {reg["base"]} in 0.11s\n'
               f'optimizer statistics: off\nserving SPARQL at http://127.0.0.1:{port}/sparql\n').encode()
        ready = p.wire(dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=dict(
            type="literal", value="101277080", datatype="http://www.w3.org/2001/XMLSchema#integer"))])))
    else:
        log, ready = b"", b"ready 101277080\n"
    start = 1000*(job["slot"]+1)
    rec = dict(slot=job["slot"], exe=program["sha"], starts=1, exit=-15 if port else 0,
               rss=10, start=start, ready_ns=start+1, ready_end=len(log), ready=b64encode(ready).decode(),
               calls=[], end=start+900, launch=launch, log_sha=p.sha(log), user_us=1, kernel_us=2,
               scratch_empty=True)
    for i in range(2):
        vals = {"status": "ok", "start": 1, mode+"_ns": 8+i, "wall_ns": 10}
        if not port:
            vals["id_rows" if mode == "ids" else "owned_rows"] = len(p.oracle(name))
        rec["calls"].append(dict(case=name, sent=p.sha(p.query(name)), begin=start+10+100*i,
                                 end=start+22+100*i, stderr_end=len(log), result=vals,
                                 body=b64encode(sample(name)).decode()))
    return rec, log


class Protocol(unittest.TestCase):
    def test_schedule_and_balance(self):
        for panel, blocks, stock in product(p.PANELS, p.BLOCKS, (False, True)):
            arms = p.policies(panel, stock)
            jobs = p.schedule(panel, blocks, stock)
            n = 9*len(arms)
            self.assertEqual(len(jobs), (blocks+2)*n)
            self.assertEqual([j["slot"] for j in jobs], list(range(len(jobs))))
            groups = [jobs[i:i+n] for i in range(0, len(jobs), n)]
            ranks = defaultdict(list)
            for batch in groups:
                labels = [(j["mode"], j["case"], j["arm"]) for j in batch]
                self.assertEqual(set(labels), set(product(p.MODES, p.PANELS[panel], arms)))
                for i, key in enumerate(labels):
                    if batch[0]["phase"] == "timed":
                        ranks[key].append(i % len(arms))
            for start in range(0, len(groups), 2):
                a, b = (groups[0], groups[-1]) if not start else (groups[start-1], groups[start])
                seq = lambda g: [(j["mode"], j["case"], j["arm"]) for j in g]
                self.assertEqual(seq(a), seq(b)[::-1])
            for positions in ranks.values():
                self.assertEqual(2*sum(positions), blocks*(len(arms)-1))
                if len(arms) == blocks:
                    self.assertEqual(set(positions), set(range(blocks)))

    def test_controls(self):
        self.assertEqual(p.policies("A", True)["stock"], {})
        self.assertEqual(p.policies("A")["unset"], {})
        self.assertEqual(len(p.policies("B")), 8)
        for step in ("linear", "gallop", "checked"):
            self.assertEqual(p.policies("B")["fence-"+step],
                             dict(TL_IRI_IN="ids", TL_MERGE_STEP=step, TL_MERGE_SIP="fence"))
        for choice in ("span", "decode", "gather"):
            self.assertEqual(p.policies("C")[choice], dict(TL_IRI_IN="ids", TL_SUBJECT_ACCESS=choice))

    def test_launch_without_a_process(self):
        poison = dict(TL_FAKE="bad", TL_MERGE_SIP="fence", TRIPLELIGHT_TRACE_PLAN="1",
                      TL_IRI_IN="postings", TL_MERGE_STEP="checked", TL_SUBJECT_ACCESS="gather")
        with patch.dict(os.environ, poison), patch.object(run.worker.socket, "socket") as sock, \
             patch.object(run.Session, "await_ready"), patch.object(run.worker.subprocess, "Popen") as spawn:
            sock.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 49991)
            for panel in p.PANELS:
                reg = registration(Path("/synthetic/trial"), panel, stock=True)
                for job in reg["jobs"]:
                    if job["phase"] != "before":
                        continue
                    rec, _ = fake(reg, job)
                    cmd = rec["launch"]
                    w = run.Session(job["mode"], cmd["argv"][0], p.options(reg["base"]),
                                    cmd["env"]["TRIPLELIGHT_SCRATCH_DIR"])
                    w.start(environment=p.environment(reg, job))
                    args, kw = spawn.call_args
                    self.assertEqual(args[0], cmd["argv"])
                    self.assertEqual(kw["env"], cmd["env"])
                    self.assertFalse(any(s.startswith("--merge-sip") for s in args[0]))
                    hook = run.LaunchGuard()
                    hook.active = reg, job, w, {}
                    call = (w.binary, args[0], None, kw["env"])
                    with self.assertRaises(ValueError):
                        hook("subprocess.Popen", (*call[:3], dict(call[3], TL_FAKE="bad")))
                    hook("subprocess.Popen", call)
                    with self.assertRaises(ValueError):
                        hook("subprocess.Popen", call)

    def test_capture_against_mock_transports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = registration(root, "C")
            (root/"workers").mkdir()
            for mode in p.MODES:
                job = next(j for j in reg["jobs"] if j["mode"] == mode and j["arm"] == "gather")
                rec, log = fake(reg, job)
                hook = run.LaunchGuard()
                requests = []

                def launch(w, *, environment, stderr):
                    self.assertEqual(environment, dict(p.BASE_ENV, TL_IRI_IN="ids",
                                                       TL_SUBJECT_ACCESS="gather"))
                    w.starts += 1
                    w.proof = b64decode(rec["ready"])
                    stderr.write(log)
                    cmd = rec["launch"]
                    if mode == "http":
                        w.port = cmd["port"]
                    hook("subprocess.Popen", (w.binary, cmd["argv"], None, cmd["env"]))
                    w.proc = SimpleNamespace(args=cmd["argv"], poll=lambda: None)

                def exchange(w, data):
                    reply = rec["calls"][len(requests)]
                    requests.append(data)
                    return reply["result"], b64decode(reply["body"])

                def finish(w, data):
                    data.update(exit=rec["exit"], rss=123, user_us=12, kernel_us=3)

                with patch.object(run.Session, "start", launch), patch.object(run.Session, "ask", exchange), \
                     patch.object(run.Session, "finish", finish), patch.object(run.resource, "setrlimit"), \
                     patch.object(run.resource, "getrlimit", return_value=(run.resource.RLIM_INFINITY,)*2), \
                     patch.object(run.time, "monotonic_ns", side_effect=range(100, 1000, 100)), \
                     patch.object(run.os, "getloadavg", return_value=(0, 0, 0)):
                    entry, clean = run.arm(root, reg, job, hook)
                self.assertIsNone(hook.active)
                self.assertTrue(clean)
                self.assertEqual(entry["errors"], [])
                self.assertEqual(requests, [p.query(job["case"])]*2)
                self.assertFalse(audit.inspect(root, reg, job, entry)[1]["errors"])
                with self.assertRaises(ValueError):
                    audit.inspect(root, reg, job, dict(entry, receipt=None))

    def test_jena_terms_and_order(self):
        for case, ref in p.references().items():
            doc = p.decode(sample(case))
            self.assertEqual(p.grade(case, sample(case))["jena"], ref["jena"])
            rows = doc["results"]["bindings"]
            for bad in (sample(case).replace(b"integer", b"string"),
                        sample(case).replace(b'"uri"', b'"literal"'),
                        sample(case).replace(b'"country":', b'"country":{},"country":'),
                        sample(case).replace(b'"products","makers"', b'"makers","products"')):
                with self.assertRaises(ValueError):
                    p.grade(case, bad)
            for variant in (rows[::-1], rows[1:], [rows[0]] + rows[:-1]):
                doc["results"]["bindings"] = variant
                with self.assertRaises(ValueError):
                    p.grade(case, p.wire(doc))

    def test_corrupt_enrollment(self):
        reg = registration(Path("/synthetic/trial"), "B", stock=True)
        pins.verify_contract(reg)
        for section, value in (("blocks", 6), ("kit", "f"*64), ("policies", {})):
            with self.assertRaises(ValueError):
                pins.verify_contract(dict(reg, **{section: value}))
        missing = registration(Path("/synthetic/trial"), "C")
        with patch.object(pins, "AB_BUILD", missing["builds"]["candidate"]["pin"]):
            with self.assertRaisesRegex(ValueError, "subject access"):
                pins.verify_contract(missing)
        candidate = reg["builds"]["candidate"]
        bad = candidate["entries"] + p.sha(b"2\n") + "  workers.rc\n"
        with self.assertRaises(ValueError):
            pins.expected_hashes(dict(candidate, entries=bad, pin=p.sha(bad.encode())))
        reg["builds"]["stock"]["executables"]["ids"]["sha"] = "0"*64
        with self.assertRaises(ValueError):
            pins.verify_contract(reg)

    def test_receipt_mutations(self):
        reg = registration(Path("/synthetic/trial"), "B")
        for mode in p.MODES:
            job = next(j for j in reg["jobs"] if j["mode"] == mode)
            rec, log = fake(reg, job)
            self.assertFalse(evidence.inspect(reg, job, rec, log)["errors"])
            paths = [(("ready",), "?"), (("exit",), 5), (("scratch_empty",), False),
                     (("calls", 0, "sent"), "stale"), (("calls", 1, "begin"), rec["start"]),
                     (("calls", 0, "body"), ""), (("calls", 0, "result", "wall_ns"), 1),
                     (("launch", "env", "TRIPLELIGHT_TRACE_PLAN"), "1")]
            if mode != "http":
                paths.append((("calls", 1, "result", "owned_rows" if mode == "owned" else "id_rows"), 77))
            for path, replacement in paths:
                altered = deepcopy(rec)
                at = altered
                for k in path[:-1]:
                    at = at[k]
                at[path[-1]] = replacement
                self.assertTrue(evidence.inspect(reg, job, altered, log)["errors"])
            rec["calls"] = rec["calls"][:1]
            rec["calls"][0]["result"] = dict(status="client_timeout", aborted=True, wall_ns=7)
            self.assertTrue(evidence.inspect(reg, job, rec, log)["errors"])

    def test_ratios(self):
        self.assertEqual(metrics.geometric([Fraction(1, 2), Fraction(2)]), "1.000000")
        self.assertEqual(metrics.geometric([Fraction(2), Fraction(1)]), "1.414214")
        self.assertEqual(metrics.decimal(Fraction(3, 2000000)), "0.000002")
        self.assertEqual(metrics.rank([4, 1, 3, 2]), dict(p50=2, p95=4, p99=4))


class Interactions(unittest.TestCase):
    def test_crossed_matrix(self):
        reg = registration(Path("/synthetic/trial"), "D", 8)
        pins.verify_contract(reg)
        self.assertEqual(len(reg["jobs"]), 810)
        self.assertEqual(len(reg["policies"]), 9)
        self.assertEqual(len({p.wire(x) for x in reg["policies"].values()}), 9)
        with patch.object(pins, "AB_BUILD", reg["builds"]["candidate"]["pin"]):
            with self.assertRaisesRegex(ValueError, "subject access"):
                pins.verify_contract(reg)
        calls, workers = [], []
        for job in reg["jobs"]:
            if job["phase"] == "timed":
                workers.append(dict(job, open_ns=12, elapsed_ns=47, rss=512, kernel_us=2, user_us=1))
                for turn in ("first","repeat"):
                    # A disadvantage on one combination, everywhere else constant.
                    t = 16 if job["arm"]=="ordered-checked" else 8
                    calls.append(dict(job, turn=turn, analysis_ns=t, wall_ns=t+2))
        report, pairs = metrics.compare(reg, calls, workers)
        self.assertEqual(len(pairs), 24 * 36 * 8)
        self.assertEqual(len(report["interactions"]), 96)
        for row in report["interactions"]:
            loss = row["seed"] == "ordered" and row["step"] == "checked"
            self.assertEqual(row["geometric_mean"], "2.000000" if loss else "1.000000")
        with self.assertRaisesRegex(ValueError, "timing support"):
            metrics.compare(reg, calls[:-1], workers)


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main()
