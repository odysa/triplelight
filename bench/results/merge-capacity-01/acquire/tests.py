"""Offline checks use no engine, snapshot, launch, machine metadata or scratch files."""

import base64
from collections import Counter
import copy
from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import metrics
import evidence
import pins
import protocol as p
import run
import score


JOBS = p.schedule()
ROOT = Path("/fixtures/capacity468-raw")
BUILD = ROOT.parent/pins.BUILD_DIR
PROGRAM = str(BUILD/pins.BINARY)
STUB = dict(root=str(ROOT), base="/fixtures/sip203/base", build=dict(program=dict(path=PROGRAM)))
SEAL = p.file_hash(p.HERE/"SHA256SUMS")


def encode(data):
    return base64.b64encode(data).decode("ascii")


def reply(case):
    doc = dict(head=dict(vars=p.FIELDS), results=dict(bindings=p.oracle(case)))
    return p.wire(doc)


def marker(item, counters=None, pso=None, accepted=6):
    name, choice = item["case"], item["choice"]
    policy = {"O": "off", "F": "fence"}[choice]
    if pso is None:
        pso = int(name != "types3")
    route, counts = "absent", [0]*6
    if pso:
        if choice == "O":
            route = "off"
        else:
            # Deliberately different from historical geometry. No fitted value gate.
            route, counts = "accepted", [accepted, 0, 8*accepted, 2*accepted, 6*accepted, accepted]
    fields = [pso]*3 + counts + [0]
    line = f"merge_sip_v1 entry=query request={policy} effective={policy} status=ok route={route}"
    line += "".join(f" {field}={n}" for field, n in zip(p.COUNTERS, fields, strict=True))
    if counters is None:
        counters = [[0]*5 for _ in range(9)]
        counters[2] = [13, 2, 2, 3000, 0]
    return (line+"\ncache454 "+str(counters)+"\n").encode("ascii")


def plan():
    host = dict(boot="a"*64, interpreter="b"*64, memory=2**32, cpus=8, os="x", arch="y", python="z")
    build = dict(pin=pins.BUILD, entries=(p.HERE/"build454.sha256").read_text(), directory=str(BUILD),
                 program=dict(path=PROGRAM, sha=pins.BINARY_SHA, stamp=[1, 2, 3, 4, 5]))
    return dict(**pins.settings(SEAL, ["5"*64]), root=str(ROOT), base=STUB["base"],
                snapshot=p.decode((p.HERE/"base.json").read_bytes()), host=host, build=build)


def fake(job):
    slot = job["slot"]
    scratch = str(evidence.folder(ROOT, job)/"scratch")
    launch = p.expected_launch(job, PROGRAM, STUB["base"], scratch, None)
    t = 1000+slot*100000
    rec = dict(slot=slot, launch=launch, exit=0, ready_end=0, rss=65536,
               load_before=[1, 1, 1], load_after=[1.25, 1, 1], user_us=10, kernel_us=5, start=t, ready_ns=t+10, end=t+90000,
               ready=encode(b"ready 101277080 sipcross454-v1\n"), calls=[])
    log = b""
    for i, item in enumerate(job["turns"]):
        case = item["case"]
        n = 1000
        if job["panel"] == "active" and job["arm"] == "FO":
            n = [900, {162: 1300, 163: 1000, 164: 800}[job["cache_mb"]], 1100][i]
        if job["trace"]:
            counts = [[0]*5 for _ in range(9)]
            counts[2] = [11+i, 1+i+int(job["arm"] == "FO"), 1+i, 3000, 0]
            log += marker(item, counts)
        t0 = t+100+i*20000
        status = dict(status="ok", wall_ns=n+50, ids_ns=n, id_rows=len(p.oracle(case)), start=1)
        rec["calls"].append(dict(**item, begin=t0, end=t0+n+100,
                                 sent=p.sha(p.frame(item)), stderr_end=len(log),
                                 body=encode(reply(case)), result=status))
    rec["log_sha"] = p.sha(log)
    return rec, log


def fake_attempt(reg, fail=False):
    files = {}
    def put(name, obj):
        files[ROOT/name] = p.wire(obj)
        return p.sha(files[ROOT/name])
    pin = put("plan.json", reg)
    start = put("begin.json", dict(reg=pin, tick=1, utc=2, boot="a"*64, exclusive=True))
    ledger, size = [], 0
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
        size += len(log)+len(p.wire(rec))
        ledger.append(p.wire(dict(slot=index, errors=errors, receipt=digest)))
    files[ROOT/"index.jsonl"] = b"".join(ledger)
    close = put("close.json", dict(reg=pin, begin=start, boot="a"*64, tick=40000000, utc=40000001, raw_bytes=size,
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


class Assignment(unittest.TestCase):
    def test_pins_and_answer_lock(self):
        pins.verify(plan())
        for case, digest in p.REQUESTS.items():
            self.assertEqual(p.file_hash(p.HERE/"queries"/(case+".rq")), digest)
        q = p.query("feature7")
        self.assertEqual(q.count(b"ex:Feature7"), 1)
        self.assertEqual(q.replace(b"ex:Feature7", b"ex:Feature3"), p.query("feature3"))
        self.assertEqual({0, 3, 24}, {i for i in range(40) if 3 in
                                      {i, (7*i+3) % 40, (13*i+11) % 40}})
        self.assertTrue({0, 3, 24}.isdisjoint({7, 12}))
        self.assertEqual(p.counts("feature3"), dict.fromkeys(("CH", "DE", "GB"), (22000, 275)))
        self.assertEqual(p.counts("feature7"), dict.fromkeys(("CA", "US"), (22000, 275)))
        for key, expected in {"types3": 33000, "types4": 44000, "feature3": 66000, "feature7": 44000}.items():
            self.assertEqual(sum(n for n, _ in p.counts(key).values()), expected)

    def test_exact_schedule(self):
        self.assertEqual([j["slot"] for j in JOBS], list(range(324)))
        before, timed, after = JOBS[:18], JOBS[18:-18], JOBS[-18:]
        self.assertTrue(all(j["trace"] for j in before + after))
        self.assertTrue(all(not j["trace"] for j in timed))
        for x, y in zip(before, reversed(after), strict=True):
            self.assertEqual(x["phase"], "before")
            self.assertEqual(y["phase"], "after")
            self.assertEqual({**x, "phase": "after", "block": 16, "slot": 323-x["slot"]}, y)
        for job in JOBS:
            prior = "types3" if job["panel"] == "bypass" else "types4"
            target = "feature3" if job["panel"] == "heldout" else "feature7"
            self.assertEqual([i["role"] for i in job["turns"]], ["prior", "target", "repeat"])
            self.assertEqual([i["case"] for i in job["turns"]], [prior, target, target])
            self.assertIn(job["arm"], ("OO", "FO"))
            self.assertEqual("".join(i["choice"] for i in job["turns"]), job["arm"]+"O")
            self.assertEqual(job["mode"], "ids")
        self.assertEqual(sum(len(j["turns"]) for j in JOBS), 972)
        self.assertEqual(sum(len(j["turns"]) for j in timed), 864)

    def test_order_balance(self):
        timed = JOBS[18:-18]
        ranks, individual, orders, cycles, panels, caps = (Counter() for _ in range(6))
        last_p = last_c = None
        for b in range(16):
            block = timed[b*18:(b+1)*18]
            grid = set()
            for pos, (a, z) in enumerate(zip(block[::2], block[1::2], strict=True)):
                panel, cap = a["panel"], a["cache_mb"]
                grid.add((panel, cap))
                self.assertEqual((a["block"], z["block"]), (b, b))
                self.assertEqual((z["panel"], z["cache_mb"]), (panel, cap))
                self.assertNotEqual(panel, last_p)
                self.assertNotEqual(cap, last_c)
                last_p, last_c = panel, cap
                self.assertEqual({a["arm"], z["arm"]}, {"OO", "FO"})
                self.assertEqual([p.frame(i) for i in a["turns"][1:]],
                                 [p.frame(i) for i in z["turns"][1:]])
                ranks[panel, cap, pos] += 1
                orders[pos, a["arm"]] += 1
                cycles[b//4, panel, cap, a["arm"]] += 1
                panels[pos, panel] += 1
                caps[pos, cap] += 1
                for i, w in enumerate((a, z)):
                    individual[panel, cap, w["arm"], pos*2+i] += 1
            self.assertEqual(grid, {(a, b) for a in ("active", "bypass", "heldout") for b in (162, 163, 164)})
        self.assertEqual(Counter(ranks.values()), {1: 18, 2: 63})
        self.assertEqual(Counter(individual.values()), {1: 288})
        self.assertEqual(Counter(orders.values()), {8: 18})
        self.assertEqual(Counter(cycles.values()), {2: 72})
        for c in (panels, caps):
            self.assertEqual(Counter(c.values()), {5: 18, 6: 9})

    def test_ambient_environment(self):
        for name in ("TL_MERGE_SIP", "TL_PHYSICAL", "TRIPLELIGHT_TRACE_PLAN", p.CACHE, p.TRACE):
            with self.subTest(name=name), patch.dict(pins.os.environ, {name: "0"}, clear=True):
                with self.assertRaisesRegex(ValueError, "ambient"):
                    pins.plan(ROOT, BUILD, SEAL, [])

    def test_environment_and_transport(self):
        for job in (JOBS[0], JOBS[19]):
            scratch = str(evidence.folder(ROOT, job)/"scratch")
            process = run.Session("ids", PROGRAM, p.options(job, STUB["base"]), scratch)
            guard = run.LaunchGuard()
            receipt = {}
            guard.active = process, receipt, job
            for key in ("TL_MERGE_SIP", "TL_PHYSICAL", p.TRACE, p.CACHE):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    process.start(environment={**p.BASE_ENV, key: "fence"}, stderr=None)
            self.assertEqual(process.starts, 0)

            def launch(argv, stdin, stdout, stderr, env):
                guard("subprocess.Popen", (argv[0], argv, None, env))
                return SimpleNamespace(stdout=BytesIO(b"ready 101277080 sipcross454-v1\n"), poll=lambda: None)

            with patch.object(run.subprocess, "Popen", side_effect=launch):
                process.start(environment=p.BASE_ENV.copy(), stderr=None)
                self.assertRaises(ValueError, process.start, environment=p.BASE_ENV, stderr=None)
            actual = receipt["launch"]
            self.assertEqual(actual["argv"][2], str(job["cache_mb"]))
            self.assertFalse(any(v.startswith("--merge") for v in actual["argv"]))
            self.assertNotIn("TL_MERGE_SIP", actual["env"])
            for name in (p.TRACE, p.CACHE):
                self.assertEqual(actual["env"].get(name), "1" if job["trace"] else None)
            for item in job["turns"]:
                fake_child = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(b"ok 5 1 2\n{}"))
                run.worker.embedded(fake_child, p.frame(item), 10)
                self.assertEqual(fake_child.stdin.getvalue(), item["choice"].encode()+b"\t"+p.query(item["case"])+b"\n")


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

    def test_receipt_mutations(self):
        job = JOBS[3]
        for change in ("frame", "choice", "response", "time", "count", "missing", "overlap",
                       "restart", "boot", "extra", "env", "exit", "timeout", "rss", "stderr",
                       "policy", "cache", "overstartup", "load", "deadlines"):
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
            if change == "policy": rec["launch"]["env"]["TL_MERGE_SIP"] = "fence"
            if change == "cache": rec["launch"]["argv"][2] = "256"
            if change == "load": rec["load_after"][1] = -1
            if change == "overstartup":
                for line in rec["calls"]:
                    line["begin"] += 31*10**9
                    line["end"] += 31*10**9
                rec["ready_ns"] += 31*10**9
                rec["end"] += 31*10**9
            if change == "deadlines": call["result"]["wall_ns"] = 14*10**9
            self.assertTrue(evidence.inspect(STUB, job, rec, log)["errors"], change)

    def test_real_cache_signal_and_morsel_relation(self):
        job = JOBS[0]
        turn = job["turns"][0]
        self.assertTrue(job["trace"] and turn["case"] == "types4" and turn["choice"] == "F")
        # A single invocation may legitimately report multiple offers.
        self.assertEqual(p.observe(job, turn, marker(turn))["pso"], 1)
        with self.assertRaisesRegex(ValueError, "exceeds offers"):
            p.observe(job, turn, marker(turn, pso=7))
        self.assertEqual(p.observe(job, turn, marker(turn, accepted=14))["accepted"], 14)
        counters = [[0]*5 for _ in range(9)]
        counters[6] = [33, 2, 2, 600, 0]
        with self.assertRaisesRegex(ValueError, "PSO cache signal"):
            p.observe(job, turn, marker(turn, counters))
        counters[2] = [18, 0, 0, 0, 0]
        self.assertEqual(p.observe(job, turn, marker(turn, counters))["cache"][2][1], 0)
        raw = marker(turn)
        for old, new in ((b"fence", b"off"), (b"effective=fence", b"effective=off"),
                         (b"accepted", b"declined"), (b"considered=48", b"considered=47"),
                         (b"13,", b"true,"), (b"13,", b"-1,"), (b"13,", b"0, 1,"),
                         (b"13,", b"18446744073709551616,"), (b"13,", b"1.0,"),
                         (b"cache454", b"cache455"), (b"completed=1", b"completed=0")):
            self.assertIn(old, raw)
            self.assertRaises(ValueError, p.observe, job, turn, raw.replace(old, new, 1))
        for bad in (b"", raw+b"\n", raw+raw, raw.split(b"cache454")[0]):
            self.assertRaises(ValueError, p.observe, job, turn, bad)
        self.assertRaises(ValueError, p.observe, JOBS[18], turn, raw)

    def test_heldout_geometry_does_not_gate(self):
        job = next(j for j in JOBS if j["trace"] and j["panel"] == "heldout")
        item = job["turns"][1]
        roster = []
        for level in (0, 1, 2):
            route = p.observe(job, item, marker(item, pso=level))
            row = dict(**item, route=route, status="ok", turn=1)
            roster.append((job, dict(details=[row])))
        self.assertFalse(evidence.coherence(roster))
        self.assertEqual(len(evidence.coherence(roster, heldout=True)), 2)
        main = JOBS[0]["turns"][1]
        self.assertRaises(ValueError, p.observe, JOBS[0], main, marker(main, pso=0))

    def test_registration_mutations(self):
        base = plan()
        for k, v in (("cache_mb", 256), ("slot", True), ("phase", "timed"), ("block", 41),
                     ("arm", "OF"), ("mode", "owned"), ("trace", False)):
            bad = copy.deepcopy(base)
            bad["jobs"][0][k] = v
            with self.subTest(field=k), self.assertRaisesRegex(ValueError, "registration drift"):
                pins.verify(bad)
        for mutation in ("binary", "clock", "environment", "query", "forecast", "canonical", "source", "direction", "target"):
            bad = copy.deepcopy(base)
            if mutation == "binary": bad["build"]["program"]["sha"] = "a"*64
            if mutation == "clock": bad["session_s"] += 1
            if mutation == "environment": bad["env"]["TL_MERGE_SIP"] = "fence"
            if mutation == "query": bad["queries"]["feature3"]["rows"] = 2
            if mutation == "forecast": bad["forecasts"] *= 2
            if mutation == "canonical": bad["forecast_table"] = "c"*64
            if mutation == "direction": bad["timing_hypotheses"]["163"] = "lower"
            if mutation == "source": bad["predictions"]["cliff472"]["table"] = "b"*64
            if mutation == "target": bad["jobs"][0]["turns"][1]["choice"] = "F"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                pins.verify(bad)

class Replay(unittest.TestCase):
    def test_stopped(self):
        files, pin, end = fake_attempt(plan(), fail=True)
        report, rows, pairs = replay(files, pin, end)
        self.assertFalse(report["valid"])
        self.assertEqual(len(rows), 972)
        self.assertFalse(any(row["credit_ns"] for row in rows))
        self.assertEqual(len(pairs), 0)
        self.assertEqual(rows[3]["worker"], "worker failure")
        self.assertRaises(ValueError, replay, files, "0"*64, end)
        self.assertRaises(ValueError, replay, files, pin, "0"*64)
        files[ROOT/"index.jsonl"] += b"\n"
        self.assertRaises(ValueError, replay, files, pin, end)

    def test_closed(self):
        files, pin, end = fake_attempt(plan())
        report, rows, pairs = replay(files, pin, end)
        self.assertTrue(report["valid"])
        self.assertLess(report["raw_bytes"], 8 << 20)
        self.assertEqual(len(pairs), 720)
        self.assertEqual(len(report["routes"]), 36)
        self.assertEqual(len(report["processes"]), 18)
        self.assertEqual(len(report["profiles"]), 90)
        self.assertEqual(len(report["contrasts"]), 45)
        self.assertEqual(len(report["controls"]), 12)
        self.assertEqual(len(report["crossings"]), 15)
        miss = report["timing_hypotheses"]
        self.assertEqual([r["correct"] for r in miss], [False]*3)
        self.assertEqual([r["comparison"] for r in miss], ["164/162", "162", "164"])
        self.assertAlmostEqual(miss[0]["ratio"], 8/13)
        trend = next(r for r in report["crossings"] if r["numerator"] == ("active", 164, "target"))
        self.assertEqual(trend["by_block"], [8/13]*16)
        self.assertEqual(trend["wins"], 16)
        self.assertEqual(len(trend["omit_block"]), 16)
        for value in trend["omit_block"]:
            self.assertAlmostEqual(value, 8/13)
        # A report must serialize unequivocally, including exact-direction summaries.
        p.decode(p.wire(report))
        self.assertEqual(sum(row["credit_ns"] != "" for row in rows), 864)
        self.assertTrue(all((row["phase"] == "timed") == (row["pso_reads"] == "") for row in rows))
        active = {(r["cache_mb"], r["measure"]): r for r in report["contrasts"] if r["panel"] == "active"}
        for cap, fo in ((162, 1300), (163, 1000), (164, 800)):
            for measure, ratio in (("prior", .9), ("target", fo/1000), ("repeat", 1.1),
                                   ("prior_target", (900+fo)/2000), ("all", (2000+fo)/3000)):
                result = active[cap, measure]
                self.assertAlmostEqual(result["ratio"], ratio)
                self.assertAlmostEqual(result["pooled"], ratio)
                self.assertEqual(result["losses"], 16*int(ratio > 1))
                self.assertEqual(result["wins"], 16*int(ratio < 1))
                self.assertEqual(result["ties"], 16*int(ratio == 1))
                self.assertEqual(len(result["omit_cycle"]), 4)
                for arm in ("OO", "FO"):
                    self.assertEqual(result["first"][arm]["n"], 8)
                    self.assertAlmostEqual(result["first"][arm]["ratio"], ratio)
        self.assertEqual([r["first_slot"] for r in pairs[::5]], list(range(18, 306, 2)))
        signals = report["diagnostics"]
        self.assertEqual(len(signals), 450)
        self.assertEqual(list(signals[0]), ["phase", "cache_mb", "panel", "role", "metric",
                                            "OO", "FO", "FO_minus_OO"])
        self.assertEqual(len({tuple(list(r.values())[:5]) for r in signals}), 450)
        for r in signals:
            n = len(p.MEASURES[r["role"]])
            self.assertEqual(r["FO_minus_OO"], n if r["metric"] == "pso_misses" else 0)
        # The synthetic observations deliberately miss the forecasts.
        scores = score.compare(signals, list(score.predictions()))
        self.assertEqual(len(scores), 450)
        self.assertTrue(any(row["error_OO"] for row in scores))
        self.assertTrue(report["valid"])
        # A missed mark in either sweep cannot earn timing credit.
        files[evidence.folder(ROOT, JOBS[0])/"stderr"] += b"extra"
        self.assertRaises(ValueError, replay, files, pin, end)

    def test_near_tie(self):
        from fractions import Fraction
        n = 10**9
        value = Fraction(n*n, (n+1)*(n-1))
        self.assertEqual(float(value), 1.0)
        result = metrics.assess([value]*16)
        self.assertEqual(result["direction"], "higher")
        self.assertEqual((result["wins"], result["ties"], result["losses"]), (0, 0, 16))

    def test_attribution_and_clock(self):
        self.assertFalse(pins.in_session(781*10**9, 1, pins.RESERVE))
        self.assertFalse(pins.in_session(1, 901*10**9))
        self.assertEqual(metrics.rank(list(range(16))), {"p50": 7, "p95": 15, "p99": 15})
        self.assertRaises(ValueError, metrics.assess, [1]*15)
        self.assertRaises(ValueError, metrics.paired_rows, [])
        files, pin, _ = fake_attempt(plan())
        final = p.decode(files[ROOT/"close.json"])
        final["utc"] += 901*10**9
        files[ROOT/"close.json"] = p.wire(final)
        report, rows, pairs = replay(files, pin, p.sha(p.wire(final)))
        self.assertFalse(report["valid"])
        self.assertFalse(any(r["credit_ns"] for r in rows))
        self.assertFalse(pairs)


class Predictions(unittest.TestCase):
    def test_frozen_sources(self):
        expected = list(score.predictions())
        self.assertEqual(len(expected), 360)
        lines = ["\t".join(expected[0])]
        all_rows = lines + ["\t".join(map(str, r.values())) for r in expected]
        self.assertEqual(p.sha(("\n".join(all_rows)+"\n").encode()), pins.REGISTERED)
        lines += ["\t".join(map(str, r.values())) for r in expected if r["panel"] == "heldout"]
        self.assertEqual(p.sha(("\n".join(lines)+"\n").encode()),
                         pins.PREDICTIONS["featureforecast471"]["table"])
        for panel, reference in zip(p.PANELS,
                                    ([-1121, 192, 2134], [0, 0, 0], [-1120, 193, 2134]), strict=True):
            deltas = [r["FO_minus_OO"] for r in expected if r["role"] == "target"
                      and r["metric"] == "pso_misses" and r["panel"] == panel]
            self.assertEqual(deltas, reference*2)

    def test_forecast_residuals(self):
        expected = list(score.predictions())
        actual = copy.deepcopy(expected)
        actual.extend(dict(r, metric="pso_bytes", OO=123, FO=124, FO_minus_OO=1)
                      for r in expected if r["metric"] == "pso_misses")
        rows = score.compare(actual, expected)
        self.assertEqual(sum(r["both_exact"] == "" for r in rows), 90)
        self.assertEqual(sum(r["both_exact"] == 1 for r in rows), 360)
        totals = score.totals(rows)
        self.assertEqual(len(totals), 6)
        self.assertEqual(sum(r["contrasts"] for r in totals), 216)
        self.assertEqual(sum(r["individual_exact"] for r in totals), 432)
        i = next(i for i, r in enumerate(actual) if r["role"] == "target" and r["metric"] == "pso_misses")
        actual[i]["FO"] += 1122
        actual[i]["FO_minus_OO"] = 1
        actual[i+1]["FO"] -= 1
        actual[i+1]["OO"] -= 1
        rows = score.compare(actual, expected)
        self.assertEqual(rows[i]["error_FO_minus_OO"], 1122)
        self.assertEqual(rows[i]["sign_exact"], 0)
        self.assertEqual(rows[i+1]["error_FO"], -1)
        self.assertEqual(rows[i+1]["both_exact"], 0)
        self.assertEqual(rows[i+1]["delta_exact"], 1)
        self.assertEqual(score.totals(rows)[0]["individual_exact"], 69)
        self.assertRaises(ValueError, score.compare, actual[:-1], expected)
        self.assertRaises(ValueError, score.compare, actual, expected + [expected[-1]])
        actual[-1] = actual[-2]
        self.assertRaises(ValueError, score.compare, actual, expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
