"""Offline symbolic fixtures only. No real workers or timers."""

from collections import Counter
from itertools import permutations, count
from contextlib import ExitStack, redirect_stdout
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as p
import runner
import report
import suite as q

CFG = dict(scale=1, pressure=0, timeout=10, memory_mib=64, cache_mib=32, threads=1, cycles=1)
BINS = {
    flavor: {
        api: dict(path="/fixture/" + flavor + "/" + exe, sha=q.digest((flavor + api).encode()))
        for api, exe in p.APIS.items()
    }
    for flavor in ("stock", "patch")
}


def body(rows):
    def cell(v):
        return (
            dict(type="uri", value=v[1:-1])
            if v.startswith("<")
            else dict(type="bnode", value="uniq" + v[2:])
        )

    return q.wire(dict(head=dict(vars=["x"]), results=dict(bindings=[{"x": cell(v)} for v in rows])))


def event(job, case, decline=False):
    mode = p.ARMS[job["arm"]]
    if job["block"] or mode is None or case["policy"] not in ("on", "pressure"):
        return b""
    stats = case["stats"]
    n = stats["candidates"]
    r = 0 if decline else stats["rows"]
    reserved = n * (28 if mode == "packed" else 20)
    status = "declined" if decline else "accepted"
    return (
        f"DIAGONAL342 mode={mode} status={status} arms={stats['arms']} candidates={n} scc_bytes={reserved}"
        f" count_seeks=32 fill_seeks={32 if n and not decline else 0} edge_seeks={n if not decline else 0} order_seeks={r} rows={r}\n"
    ).encode()


class Truth(unittest.TestCase):
    def test_floyd(self):
        nodes = range(3)
        for mask in range(512):
            edges = {(i, j) for i in nodes for j in nodes if mask & (1 << (i * 3 + j))}
            closure = edges.copy()
            for mid in nodes:
                closure |= {
                    (i, j) for i in nodes for j in nodes if (i, mid) in closure and (mid, j) in closure
                }
            self.assertEqual(q.positive(edges), {i for i in nodes if (i, i) in closure})
            for t in nodes:
                self.assertEqual(q.positive(edges, t), {i for i in nodes if (i, t) in closure})

    def test_order_shapes(self):
        graph, cases = q.prepare()
        self.assertEqual((len(graph.splitlines()), len(cases)), (835, 27))
        for name, ids in dict(
            base="amuvz",
            swapped="muvza",
            slice="mu",
            slice_swapped="uv",
            duplicate="amuvz",
            ordered="amuvz",
            prebound="aaz",
            single="muv",
        ).items():
            self.assertEqual(cases[name]["expected"], list(map(q.iri, ids)))
        for name, n in dict(eight=8, nine=9, mixed=192, skew=13, dense=20, identity=432, acyclic=0).items():
            self.assertEqual(len(cases[name]["expected"]), n)
        self.assertEqual(q.check(cases["base"], body(cases["swapped"]["expected"])), "order_mismatch")
        self.assertEqual(q.check(cases["duplicate"], body(cases["base"]["expected"] * 2)), "bag_mismatch")
        for case in cases.values():
            self.assertNotIn("\n", case["query"])
            self.assertEqual(q.check(case, body(case["expected"]), len(case["expected"])), "match")
        self.assertEqual(len(q.prepare(2)[1]["mixed"]["expected"]), 384)

    def test_parser(self):
        c = q.prepare()[1]["blank_join"]
        values = c["expected"]
        self.assertEqual(q.check(c, body(values[::-1])), "match")
        self.assertEqual(q.check(c, body([v if v != "_:C" else "_:A" for v in values])), "bag_mismatch")
        self.assertEqual(q.check(c, body([*values[:2], "_:F", *values[3:]])), "bag_mismatch")
        raw = body(values)
        for bad in (
            raw + b"x",
            raw.replace(b'"head":', b'"head":{},"head":'),
            raw.replace(b'"bnode"', b'"literal"'),
            raw.replace(b'"vars":["x"]', b'"vars":[]'),
            b"\xff",
            b"{}",
        ):
            with self.assertRaises(ValueError):
                q.check(c, bad)
        with self.assertRaises(ValueError):
            q.check(c, raw, 4)

    def test_pressure(self):
        c = q.prepare(pressure=128)[1]
        self.assertEqual(c["pressure_empty"]["stats"], dict(candidates=128, rows=0, arms=2))
        self.assertEqual(c["pressure_ring"]["stats"], dict(candidates=129, rows=1, arms=3))
        job = dict(block=0, api="ids", arm="P")
        case = c["pressure_empty"]
        marker = event(job, case, True)
        result = p.judge(job, case, dict(status="memory_limit"), None, marker, 1)
        self.assertTrue(result["admissible"])
        self.assertFalse(result["correct"])
        self.assertEqual(result["event"]["status"], "declined")
        high = dict(case, stats=dict(case["stats"], candidates=32768))
        large = event(job, high)
        ok = dict(status="ok", id_rows=0, ids_ns=1)
        over = p.judge(job, high, ok, body([]), large, 1)
        self.assertFalse(over["admissible"])
        self.assertEqual(over["trace_error"], "array payload exceeds budget")
        compact = dict(job, arm="C")
        self.assertTrue(p.judge(compact, high, ok, body([]), event(compact, high), 1)["correct"])
        with self.assertRaises(ValueError):
            q.prepare(pressure=127)
        with self.assertRaises(ValueError):
            q.prepare(2, 128)

    def test_marker(self):
        c = q.prepare()[1]
        job = dict(block=0, api="ids", arm="C")
        line = event(job, c["base"])
        self.assertEqual(p.marker(job, c["base"], line)["scc_bytes"], 100)
        for bad in (
            line + line,
            b"",
            line.replace(b"compact", b"packed"),
            line.replace(b"100", b"140"),
            line.replace(b"rows=5", b"rows=3"),
            line.replace(b"accepted", b"declined"),
        ):
            with self.assertRaises(ValueError):
                p.marker(job, c["base"], bad)
        for case in ["constant", "sequence", "inverse_arm", "identity", "nine", "single"]:
            with self.assertRaises(ValueError):
                p.marker(job, c[case], line)
        with self.assertRaises(ValueError):
            p.marker(dict(job, block=1), c["base"], line)
        for a in "SU":
            with self.assertRaises(ValueError):
                p.marker(dict(job, arm=a), c["base"], line)


class Assignment(unittest.TestCase):
    def test_latin(self):
        plan, _, cases = p.experiment(CFG, BINS)
        self.assertEqual(plan["assigned"], 920)
        self.assertEqual(plan["schedule"], p.schedule(dict(reversed(cases.items())), 1))
        for api in p.APIS:
            rows = []
            orders = []
            for b in range(1, 5):
                jobs = [r for r in plan["schedule"] if r["block"] == b and r["api"] == api]
                rows.append([j["arm"] for j in jobs])
                self.assertTrue(all(j["order"] == jobs[0]["order"] for j in jobs))
                orders.append(jobs[0]["order"])
                for job in jobs:
                    env = p.environment(plan, Path("/fixture"), job)
                    self.assertEqual(env.get("TL_PATH_UNION"), p.ARMS[job["arm"]])
                    self.assertNotIn("TL_PATH_UNION_TRACE", env)
                    cmd = p.launch(plan, job, Path("/fixture"), None if api == "ids" else 9876)
                    self.assertEqual("stock" in cmd[0], job["arm"] == "S")
            self.assertEqual(orders[0], orders[1][::-1])
            self.assertEqual(orders[2], orders[3][::-1])
            self.assertEqual(
                Counter(pair for row in rows for pair in zip(row, row[1:])),
                Counter(permutations(p.ARMS, 2)),
            )
            for column in zip(*rows):
                self.assertEqual(set(column), set(p.ARMS))

    def test_balanced(self):
        data = {
            (b, arm, "q"): dict(native=x, wall=16, correct=True, verdict="match")
            for b in range(4)
            for arm, x in zip("SUPC", [8, 8, 2, 4])
        }
        cell = report.estimate(data, range(4), ["q"], True)
        self.assertAlmostEqual(cell["clocks"]["native"]["ratio"]["S_over_C"]["gm"], 2)
        self.assertAlmostEqual(cell["clocks"]["native"]["ratio"]["P_over_C"]["gm"], 0.5)
        self.assertEqual(cell["clocks"]["wall"]["ratio"]["S_over_C"]["gm"], 1)
        self.assertEqual(report.distribution(range(1, 101))["p99_ns"], 99)
        del data[3, "S", "q"]
        self.assertNotIn("clocks", report.estimate(data, range(4), ["q"], True))


def symbolic(out):
    """Construct a wholly fictional envelope with counters in lieu of elapsed time."""
    plan, data, cases = p.experiment(CFG, BINS)
    pin = q.digest(q.wire(plan))

    def put(name, obj):
        (out / name).write_bytes(q.wire(obj))

    store = Path("/fiction")
    put("plan.json", plan)
    put("cases.json", cases)
    (out / "graph.nt").write_bytes(data)
    put("start.json", dict(plantest=True, output=str(store), plan=str(store), pin=pin, host={}))
    (out / "bodies").mkdir()
    for op in ("build", "verify"):
        put(
            op + ".launch",
            dict(
                argv=p.setup(plan, store / "graph.nt", store, op),
                env=p.environment(plan, store / "scratch"),
            ),
        )
        put(op + ".json", dict(rc=0))
    for name in ("snapshot.json", "snapshot-after.json"):
        put(name, dict(fake=True))
    t = 1000
    for job in plan["schedule"]:
        h = job["name"]
        (out / h).mkdir()
        is_http = job["api"] == "http"
        port = 11001 if is_http else None
        put(
            h + "/launch.json",
            dict(
                job=job,
                argv=p.launch(plan, job, store, port),
                env=p.environment(plan, store / h / "scratch", job),
                port=port,
                pin=pin,
                enter_ns=t,
            ),
        )
        ready = t + 10
        t += 20
        log = raw = b""
        for phase, name in p.calls(job):
            case = cases[name]
            ans = body(case["expected"])
            rec = (
                dict(status="ok", http_ns=5)
                if is_http
                else dict(status="ok", ids_ns=3, id_rows=len(case["expected"]))
            )
            seg = event(job, case)
            log += seg
            score = p.judge(job, case, rec, ans, seg, CFG["memory_mib"])
            if not score["correct"]:
                raise AssertionError(score)
            raw += q.wire(
                dict(
                    case=name,
                    phase=phase,
                    start_ns=t,
                    end_ns=t + 7,
                    body=runner.persist(out, ans),
                    record=rec,
                    score=score,
                    stderr_end=len(log),
                )
            )
            t += 9
        (out / h / "samples.jsonl").write_bytes(raw)
        (out / h / "stderr").write_bytes(log)
        put(
            h + "/receipt.json",
            dict(
                rc=-15 if is_http else 0,
                forced=False,
                peak_rss_bytes=10,
                pid=42,
                initial_stderr=0,
                ready_ns=ready,
                leave_ns=t,
                admissible=True,
                safe=True,
                log_sha=q.digest(log),
                samples_sha=q.digest(raw),
                attempted=len(raw.splitlines()),
            ),
        )
        t += 10
    put(
        "final.json",
        dict(
            pin=pin,
            rechecked=True,
            assigned=plan["assigned"],
            closed=len(plan["schedule"]),
            attempted=plan["assigned"],
            admissible=True,
            host={},
        ),
    )
    return pin


class Capture(unittest.TestCase):
    def test_offline_framing(self):
        payload = body([q.iri("a")])
        pipe = SimpleNamespace(
            stdin=BytesIO(),
            stdout=BytesIO(f"ok 5 1 {len(payload)}\n".encode() + payload + b"memory_limit 9 0 0\n"),
        )
        info, ans = runner.worker.embedded(pipe, b"first", p.BYTES)
        self.assertEqual(info, dict(status="ok", ids_ns=5, id_rows=1))
        self.assertEqual(ans, payload)
        self.assertEqual(
            runner.worker.embedded(pipe, b"second", p.BYTES), (dict(status="memory_limit", ids_ns=9), None)
        )
        self.assertEqual(pipe.stdin.getvalue(), b"first\nsecond\n")

    def test_diagnostic_blocks(self):
        # Exercise the real collector and replay with no clock, OS worker or socket.
        with TemporaryDirectory(dir=p.HERE) as d, ExitStack() as st:
            root = Path(d)
            folder = root / "plan"
            out = root / "run"
            cfg = SimpleNamespace(stock_bin=None, patch_bin=None, out=folder, **CFG)
            st.enter_context(patch.object(p, "binaries", return_value=BINS))
            stream = st.enter_context(redirect_stdout(StringIO()))
            runner.freeze(cfg)
            pin = stream.getvalue().strip()
            plan, cases = p.load(folder, pin)
            jobs = {j["name"]: j for j in plan["schedule"]}
            queries = {c["query"].encode(): c for c in cases.values()}
            t = count(100, 100)

            def popen(cmd, *, cwd, stderr, **_):
                return SimpleNamespace(pid=10, job=jobs[cwd.name], log=stderr)

            def exchange(proc, port, text, limit):
                case = queries[text]
                proc.log.write(event(proc.job, case))
                if proc.job["name"] == "001" and case == cases["base"]:
                    return dict(status="timeout"), None, next(t), next(t)
                ans = body(case["expected"])
                rec = dict(http_ns=2) if port else dict(ids_ns=1, id_rows=len(case["expected"]))
                return dict(status="ok", **rec), ans, next(t), next(t)

            def fake_setup(command, **_):
                if command[1] == "build-disk":
                    (out / "store").mkdir()
                    (out / "store" / "FAKE").write_bytes(b"symbolic fixture")
                return SimpleNamespace(returncode=0)

            def fake_finish(proc, aborted, http):
                return dict(rc=-15 if http else 0, forced=False, peak_rss_bytes=1)

            st.enter_context(patch.object(p, "load", return_value=(plan, cases)))
            st.enter_context(patch.object(runner, "host", return_value={}))
            st.enter_context(patch.object(runner, "monotonic_ns", new=lambda: next(t)))
            st.enter_context(patch.object(runner.subprocess, "run", new=fake_setup))
            st.enter_context(patch.object(runner.subprocess, "Popen", new=popen))
            st.enter_context(patch.object(runner.worker.Worker, "await_ready", return_value=None))
            st.enter_context(patch.object(runner, "finish", new=fake_finish))
            st.enter_context(patch.object(runner, "exchange", new=exchange))
            socket = st.enter_context(patch.object(runner.socket, "socket"))
            socket.return_value.__enter__.return_value.getsockname.return_value = ("mock", 10123)
            self.assertEqual(runner.run(SimpleNamespace(pin=pin, plan=folder, output=out)), 1)
            result = report.audit(folder, pin, out)
            self.assertEqual(
                result["coverage"],
                dict(correct=215, failed=1, unverified=0, blocked=704, assigned=920, attempted=216),
            )
            self.assertEqual(result["closed"], 8)
            self.assertFalse(result["timing_evidence"])
            self.assertEqual(result["failures"][0]["reason"], "timeout")


class Replay(unittest.TestCase):
    def test_symbolic(self):
        with TemporaryDirectory(dir=p.HERE) as d:
            out = Path(d)
            pin = symbolic(out)
            result = report.audit(out, pin, out)
            self.assertEqual(
                result["coverage"],
                dict(assigned=920, attempted=920, blocked=0, unverified=0, correct=920, failed=0),
            )
            self.assertTrue(result["timing_evidence"])
            with self.assertRaises(ValueError):
                report.audit(out, "x", out)
            for f in (
                out / "003" / "stderr",
                out / "015" / "samples.jsonl",
                out / "cases.json",
                next((out / "bodies").iterdir()),
            ):
                old = f.read_bytes()
                f.write_bytes(old + b"!")
                with self.assertRaises(ValueError):
                    report.audit(out, pin, out)
                f.write_bytes(old)
            f = out / "021" / "launch.json"
            old = f.read_bytes()
            launch = p.read(old)
            launch["env"]["TL_PATH_UNION_TRACE"] = "1"
            f.write_bytes(q.wire(launch))
            with self.assertRaises(ValueError):
                report.audit(out, pin, out)
            f.write_bytes(old)
            (out / "final.json").unlink()
            (out / "040" / "receipt.json").unlink()
            result = report.audit(out, pin, out)
            self.assertFalse(result["timing_evidence"])
            self.assertEqual(result["coverage"]["unverified"], 22)
            (out / "040" / "samples.jsonl").unlink()
            result = report.audit(out, pin, out)
            self.assertEqual(result["coverage"]["blocked"], 22)
            self.assertFalse(result["valid"])


if __name__ == "__main__":
    unittest.main()
