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
import accounting
import membership
import matrix
import protocol as p
import runner
import report
import suite as q

CFG = dict(
    scale=1, pressure=0, boundary_depth=0, timeout=10, memory_mib=64, cache_mib=32, threads=1, cycles=1
)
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


def event(job, case, decline=False, *, slots=None, rank=None, capacity=None, complete=1):
    mode = p.ARMS[job["arm"]]
    if job["block"] or mode is None or case["policy"] not in ("on", "pressure"):
        return b""
    stats = case["stats"]
    n = stats["candidates"]
    r = 0 if decline else stats["rows"]
    status = "declined" if decline else "accepted"
    count = 32
    fill = 32 if n and not decline else 0
    reserved = n * (28 if mode == "packed" else 20)
    extra = ""
    search = n if not decline else 0
    if mode in ("single", "adaptive"):
        count, fill = 0, 32
        if rank is None:
            rank = 0 if not n else 4 if mode == "single" or n > 65535 else 2
        if slots is None:
            slots = n if rank else 0
        if capacity is None:
            capacity = n
        reserved = rank * (3 * n + 4 * slots)
        extra = (
            f" id_capacity={capacity} rank_bytes={rank} stack_capacity={slots} domain_complete={complete}"
        )
    if mode in ("plain", "bits", "span"):
        count, fill = 0, 32
        if slots is None:
            slots = 16 * n
        if capacity is None:
            capacity = n
        h = membership.hierarchy(n) if mode != "plain" else 0
        reserved = 4 * n + slots + h
        if mode == "span":
            i = membership.column(n)[0]
            peak = i + i // 2 if n > 129 else i
            output = r * 32
            k = max(peak, i + max(reserved, h + output))
            extra = (
                f" id_bytes={i} id_peak_bytes={peak} fresh_bytes={h} stack_bytes={slots}"
                f" output_bytes={output} component_peak_bytes={k} domain_complete={complete}"
            )
        else:
            extra = f" id_capacity={capacity} fresh_bytes={h} stack_bytes={slots} domain_complete={complete}"
    return (
        f"DIAGONAL342 mode={mode} status={status} arms={stats['arms']} candidates={n} scc_bytes={reserved}"
        f" count_seeks={count} fill_seeks={fill} edge_seeks={search} order_seeks={r} rows={r}{extra}\n"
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


class Adaptive(unittest.TestCase):
    def test_domain_and_payload(self):
        job = dict(api="ids", arm="A", block=0)
        for n, r, cap, slots, memory in (
            (65535, 2, 65535, 4, 1),
            (65536, 4, 65536, 384, 2),
            (65534, 2, 65535, 4, 1),
            (40960, 2, 40960, 40960, 1),
            (65535, 2, 65535, 65535, 64),
        ):
            case = dict(policy="pressure", stats=dict(arms=4, candidates=n, rows=1))
            raw = event(job, case, slots=slots, rank=r, capacity=cap)
            observed = p.marker(job, case, raw, memory)
            self.assertEqual(
                accounting.search(observed)["search_array_bytes"], 8 * cap + r * (3 * n + 4 * slots)
            )
            with self.assertRaises(ValueError):
                p.marker(job, case, event(job, case, slots=slots, rank=6 - r, capacity=cap), memory)
        low = dict(policy="pressure", depth=256, stats=dict(arms=4, candidates=65535, rows=1))
        for slots in (0, 4, 256, 383, 65535):
            with self.assertRaises(ValueError):
                p.marker(job, low, event(job, low, slots=slots), 1)
        self.assertEqual(p.marker(job, low, event(job, low, slots=384), 1)["scc_bytes"], 396282)
        single = dict(job, arm="B")
        self.assertEqual(p.marker(single, low, event(single, low), 64)["rank_bytes"], 4)
        with self.assertRaises(ValueError):
            p.marker(single, low, event(single, low, slots=384), 64)

    def test_refusals_and_partial_census(self):
        job = dict(api="http", arm="A", block=0)
        case = dict(policy="pressure", stats=dict(arms=4, candidates=65536, rows=2))
        for n, cap, r, k in ((65536, 65535, 0, 0), (1000, 512, 0, 0), (65536, 65536, 4, 12288)):
            sampled = dict(case, stats=dict(case["stats"], candidates=n))
            line = event(job, sampled, True, capacity=cap, slots=k, rank=r, complete=int(bool(r)))
            result = p.judge(job, case, dict(status="memory_limit"), None, line, 1 if not r else 2)
            self.assertTrue(result["admissible"])
            self.assertFalse(result["correct"])
            self.assertIsNone(accounting.search(result["event"]))
        high = dict(case, stats=dict(case["stats"], candidates=65535))
        early = event(job, high, True, slots=12288)
        self.assertEqual(p.marker(job, high, early, 1)["scc_bytes"], 491514)
        for bad in (
            early.replace(b"rows=0", b"rows=1"),
            early.replace(b"count_seeks=0", b"count_seeks=8"),
            early.replace(b"491514", b"491513"),
            early.split(b" id_capacity")[0],
        ):
            with self.assertRaises(ValueError):
                p.marker(job, high, bad, 1)
        k = dict(job, arm="P")
        with self.assertRaises(ValueError):
            p.marker(
                k, case, event(k, case, True).rstrip() + b" id_capacity=0 rank_bytes=0 stack_capacity=0", 1
            )

    def test_completion_is_mandatory_and_distinct_from_count(self):
        case = dict(policy="pressure", stats=dict(arms=3, candidates=65536, rows=1))
        short = dict(case, stats=dict(case["stats"], candidates=513))
        for arm in "BA":
            job = dict(api="ids", arm=arm, block=0)
            capped = event(job, case, True, capacity=65535, rank=0, complete=0)
            partial = event(job, short, True, capacity=512, rank=0, complete=0)
            for raw in (capped, partial):
                found = p.marker(job, case, raw, 1)
                self.assertEqual(found["domain_complete"], 0)
                self.assertEqual(accounting.interpretation(found)["candidates"], "lower_bound")
                self.assertIsNone(accounting.interpretation(found)["search_reservation_bytes"])
            for bad in (
                partial.replace(b"domain_complete=0", b"domain_complete=1"),
                partial.replace(b"domain_complete=0", b"domain_complete=2"),
                partial.replace(b"id_capacity=512", b"id_capacity=514"),
                partial.split(b" domain_complete=")[0],
                partial.replace(b"edge_seeks=0", b"edge_seeks=1"),
                event(job, case, True, rank=4, complete=0),
                event(job, case, complete=0),
                event(job, case, True, rank=0, complete=0).replace(
                    b"candidates=65536", b"candidates=65537"
                ),
                event(job, case, True, rank=0, complete=1)
                .replace(b"candidates=65536", b"candidates=0")
                .replace(b"id_capacity=65536", b"id_capacity=0"),
            ):
                with self.assertRaises(ValueError):
                    p.marker(job, case, bad, 64)
        empty = q.prepare()[1]["no_candidates"]
        self.assertEqual(p.marker(job, empty, event(job, empty))["domain_complete"], 1)
        with self.assertRaises(ValueError):
            p.marker(job, empty, event(job, empty, complete=0))

    def test_declined_request_charge_and_overlap(self):
        case = dict(policy="pressure", stats=dict(arms=3, candidates=65536, rows=1))
        for arm in "PC":
            job = dict(api="http", arm=arm, block=0)
            raw = event(job, case, True)
            marker = p.marker(job, case, raw, 1)
            self.assertGreater(marker["scc_bytes"], 1 << 20)
            self.assertEqual(accounting.interpretation(marker)["scc_bytes"], "requested")
            for suffix in (
                b" domain_complete=1",
                b" id_capacity=65536 rank_bytes=4 stack_capacity=65536 domain_complete=1",
            ):
                with self.assertRaises(ValueError):
                    p.marker(job, case, raw.rstrip() + suffix, 1)
        for arm in "BA":
            job = dict(api="http", arm=arm, block=0)
            # Completed scan, initial workspace charge refused.
            zero = p.marker(job, case, event(job, case, True, rank=0), 1)
            self.assertEqual(zero["scc_bytes"], 0)
            self.assertEqual(accounting.interpretation(zero)["candidates"], "exact")
            for bad in (
                event(job, case, True, rank=4),
                event(job, case, True, rank=0, slots=4),
                event(job, case, True, rank=0).replace(b"scc_bytes=0", b"scc_bytes=16"),
            ):
                with self.assertRaises(ValueError):
                    p.marker(job, case, bad, 1)
        # The charge succeeded before realloc failed. Old plus new slots count.
        overlap = event(job, case, True, slots=12288, rank=4)
        found = p.marker(job, case, overlap, 2)
        facts = accounting.interpretation(found)
        self.assertEqual(facts["scc_bytes"], "peak_charge")
        self.assertEqual(facts["search_reservation_bytes"], 1507328)
        self.assertEqual(found["rows"], 0)
        self.assertIsNone(accounting.search(found))
        with self.assertRaises(ValueError):
            p.marker(job, case, overlap.replace(b"stack_capacity=12288", b"stack_capacity=8192"), 2)
        marks = p.marker(job, case, event(job, case, True, rank=4, slots=0), 2)
        self.assertEqual(marks["scc_bytes"], 3 * 65536 * 4)

    def test_one_pass_probe_comparison(self):
        entries = []
        case = q.prepare()[1]["dense"]
        for arm in "PCBA":
            job = dict(arm=arm, block=0, api="ids")
            marker = p.marker(job, case, event(job, case))
            entries.append(dict(api="ids", case="dense", arm=arm, event=marker))
        entries[1]["event"]["edge_seeks"] += 10
        self.assertEqual(p.compare_markers(entries), [])
        entries[-1]["event"]["fill_seeks"] += 1
        entries[-1]["event"]["edge_seeks"] += 1
        self.assertEqual([x["field"] for x in p.compare_markers(entries)], ["domain", "packed_edge_seeks"])

    def test_rank_model(self):
        for depth in (256, 8194):
            _, cases = q.prepare(boundary_depth=depth)
            for shape in ("flat", "deep"):
                for bits in ("16", "32"):
                    case = cases["boundary_" + shape + bits]
                    self.assertEqual(case["depth"], 2 if shape == "flat" else depth)
                    self.assertEqual(
                        case["expected"],
                        [q.iri("z-rank-0")],
                    )
        with self.assertRaises(ValueError):
            q.monotone_returns({(1, 2), (2, 1)})
        with self.assertRaises(ValueError):
            p.experiment(dict(CFG, cycles=0, boundary_depth=8194), BINS)
        with self.assertRaises(ValueError):
            p.experiment(dict(CFG, pressure=40960), BINS)
        edges = {(i, i + 1) for i in range(60000)} | {(60000, 60000)}
        self.assertEqual(q.monotone_returns(edges), {60000})
        small = q.graph(1, 8, 8)
        for shape in ("deep", "flat"):
            for suffix in ("tail16", "tail32"):
                rel = set().union(*(small[k] for k in ("pressure0", "pressure1", shape, suffix)))
                self.assertEqual(q.monotone_returns(rel), q.positive(rel))


class Membership(unittest.TestCase):
    def test_hierarchy_and_refill(self):
        self.assertEqual([membership.hierarchy(i) for i in (0, 1, 64, 65, 65536, 65537)],
                         [0, 8, 8, 24, 8328, 8344])
        base = q.prepare()[1]["base"]
        for arm in "LIT":
            job = dict(api="ids", arm=arm, block=0)
            line = event(job, base)
            found = p.marker(job, base, line)
            self.assertEqual(found["fresh_bytes"], 0 if arm == "L" else 8)
            self.assertEqual(found["stack_bytes"], 80)
            refill = line.replace(b"count_seeks=0", b"count_seeks=32")
            if arm == "T":
                with self.assertRaises(ValueError):
                    p.marker(job, base, refill)
            else:
                self.assertEqual(p.marker(job, base, refill)["count_seeks"], 32)
                with self.assertRaises(ValueError):
                    p.marker(job, base, refill.replace(b"fill_seeks=32", b"fill_seeks=2"))
            for bad in (
                line.replace(b"domain_complete=1", b"domain_complete=0"),
                line.replace(b"stack_bytes=80", b"stack_bytes=84"),
                line.replace(b"fresh_bytes=", b"fresh_bytes=7"),
                line.replace(b"domain_complete=1", b"domain_complete=01"),
                event(dict(job, arm="A"), base).replace(b"mode=adaptive", b"mode=" + p.ARMS[arm].encode()),
            ):
                with self.assertRaises(ValueError):
                    p.marker(job, base, bad)

    def test_guard(self):
        job = dict(api="http", arm="T", block=0)
        e = dict(policy="pressure", depth=8194, stats=dict(arms=4, candidates=65536, rows=1))
        line = event(job, e, slots=327680)
        value = p.marker(job, e, line, 1)
        self.assertEqual(value["fresh_bytes"], 8328)
        self.assertEqual(value["scc_bytes"], 598152)
        self.assertEqual(accounting.search(value)["search_array_bytes"], 618632)
        for bad in (
            event(job, e, slots=16 * 8194),
            line.replace(b"id_peak_bytes=30720", b"id_peak_bytes=20480"),
            line.replace(b"output_bytes=32", b"output_bytes=0"),
            line.replace(b"component_peak_bytes=618632", b"component_peak_bytes=618600"),
            line.replace(b"id_bytes=20480", b"id_bytes=20000"),
        ):
            with self.assertRaises(ValueError):
                p.marker(job, e, bad, 1)
        partial = (
            b"DIAGONAL342 mode=span status=declined arms=4 candidates=350 scc_bytes=0 count_seeks=0"
            b" fill_seeks=710 edge_seeks=0 order_seeks=0 rows=0 id_bytes=0 id_peak_bytes=2016"
            b" fresh_bytes=0 stack_bytes=0 output_bytes=0 component_peak_bytes=2016 domain_complete=0"
        )
        decision = p.judge(job, e, dict(status="memory_limit"), None, partial, 1)
        self.assertTrue(decision["admissible"])
        self.assertFalse(decision["correct"])
        self.assertEqual(accounting.interpretation(decision["event"])["candidates"], "lower_bound")
        for bad in (partial.replace(b"2016", b"2048", 1), partial.replace(b"domain_complete=0", b"domain_complete=1")):
            with self.assertRaises(ValueError):
                p.marker(job, e, bad, 1)
        early = event(dict(job, arm="I"), e, True, slots=163840)
        self.assertEqual(p.marker(dict(job, arm="I"), e, early, 1)["status"], "declined")

    def test_probe_families(self):
        entries = []
        case = q.prepare()[1]["dense"]
        for arm in "PCBALIT":
            job = dict(arm=arm, block=0, api="ids")
            marker = p.marker(job, case, event(job, case))
            if arm in "CL":
                marker["edge_seeks"] += 2
            entries.append(dict(api="ids", case="dense", arm=arm, event=marker))
        self.assertEqual(p.compare_markers(entries), [])
        entries[4]["event"]["edge_seeks"] += 1
        entries[6]["event"]["edge_seeks"] += 1
        self.assertEqual([entry["field"] for entry in p.compare_markers(entries)],
                         ["compact_edge_seeks", "packed_edge_seeks"])


class Assignment(unittest.TestCase):
    def test_matrix(self):
        self.assertEqual(tuple(p.ARMS), tuple(p.TREATMENTS))
        self.assertEqual(len(p.LATIN), 18)
        self.assertEqual(p.PREFLIGHT, 18)
        for row in matrix.matrix():
            jobs = p.schedule({"q": {"group": False}}, int(row["cycles"]))
            assigned = 18 * int(row["cases"]) + (len(jobs) - 18) * 22
            self.assertEqual(int(row["assigned"]), assigned)
            self.assertEqual("".join(j["arm"] for j in jobs[:9]), "SPUBCALIT"[::-1])
            self.assertEqual("".join(j["arm"] for j in jobs[9:18]), "SPUBCALIT")

    def test_plan_drift(self):
        row = matrix.matrix()[0]
        with TemporaryDirectory(dir=p.HERE) as d:
            root = Path(d)
            target = root / row["name"]
            target.mkdir()
            folder = target / "plan"
            cfg = SimpleNamespace(stock_bin=None, patch_bin=None, out=folder, **matrix.configuration(row))
            with patch.object(p, "binaries", return_value=BINS), redirect_stdout(StringIO()) as output:
                runner.freeze(cfg)
            pin = output.getvalue().strip()
            (target / "pin").write_text(pin + "\n")
            matrix.validate(root, row, pin, BINS)
            for drift in (dict(row, memory_mib="1"), dict(row, assigned="0")):
                with self.assertRaises(ValueError):
                    matrix.validate(root, drift, pin, BINS)
            (folder / "graph.nt").write_bytes(b"different")
            with self.assertRaises(ValueError):
                matrix.validate(root, row, pin, BINS)

    def test_latin(self):
        plan, _, cases = p.experiment(CFG, BINS)
        self.assertEqual(plan["assigned"], 7614)
        self.assertEqual(plan["schedule"], p.schedule(dict(reversed(cases.items())), 1))
        for api in p.APIS:
            rows = []
            orders = []
            for b in range(1, 19):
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
            for k in range(0, 18, 2):
                self.assertEqual(orders[k], orders[k + 1][::-1])
                self.assertEqual(rows[k], rows[k + 1][::-1])
            self.assertEqual(
                Counter(pair for row in rows for pair in zip(row, row[1:])),
                Counter({pair: 2 for pair in permutations(p.ARMS, 2)}),
            )
            for column in zip(*rows):
                self.assertEqual(Counter(column), Counter({key: 2 for key in p.ARMS}))

    def test_balanced(self):
        data = {
            (b, arm, "q"): dict(native=x, wall=16, correct=True, verdict="match")
            for b in range(4)
            for arm, x in zip("SUPCBALIT", [8, 8, 2, 4, 2, 1, 3, 2, 1], strict=True)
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
            comparison_errors=[],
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
                    return dict(status="timeout", http_status=503), b"query timed out", next(t), next(t)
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
                dict(correct=485, failed=1, unverified=0, blocked=7128, assigned=7614, attempted=486),
            )
            self.assertEqual(result["closed"], 18)
            self.assertFalse(result["timing_evidence"])
            self.assertEqual(result["failures"][0]["reason"], "timeout")
            error = out / "errors" / q.digest(b"query timed out")
            self.assertEqual(error.read_bytes(), b"query timed out")
            error.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                report.audit(folder, pin, out)


class Replay(unittest.TestCase):
    def test_symbolic(self):
        with TemporaryDirectory(dir=p.HERE) as d:
            out = Path(d)
            pin = symbolic(out)
            result = report.audit(out, pin, out)
            self.assertEqual(
                result["coverage"],
                dict(assigned=7614, attempted=7614, blocked=0, unverified=0, correct=7614, failed=0),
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
            (out / "342" / "receipt.json").unlink()
            result = report.audit(out, pin, out)
            self.assertFalse(result["timing_evidence"])
            self.assertEqual(result["coverage"]["unverified"], 22)
            (out / "342" / "samples.jsonl").unlink()
            result = report.audit(out, pin, out)
            self.assertEqual(result["coverage"]["blocked"], 22)
            self.assertFalse(result["valid"])


if __name__ == "__main__":
    unittest.main()
