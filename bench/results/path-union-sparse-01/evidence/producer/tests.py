"""Offline symbolic fixtures only. No real workers or timers."""

from collections import Counter
from itertools import permutations, count, product
from contextlib import ExitStack, redirect_stdout
import shutil
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import accounting
import adversary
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


def event(job, case, decline=False, *, slots=None, capacity=None, complete=1):
    """Small, invented receipts for the closed grammars. No measured counters."""
    mode = p.ARMS[job["arm"]]
    if job["block"] or mode is None or case["policy"] not in ("on", "pressure"):
        return b""
    stats = case["stats"]
    n = stats["candidates"]
    r = 0 if decline else stats["rows"]
    status = "declined" if decline else "accepted"
    edges = 0 if decline else 2*n
    if slots is None:
        slots = 16*n
    h = membership.hierarchy(n)
    reserved = 4*n + slots + h
    if mode == "sparse":
        capacity = min(n, 65535) if capacity is None else capacity
        slots = 14 * capacity
        reserved = 2*h + 2*((n+63)//64) + slots
        target = case.get("depth", min(n, 1))
        star = "depth" in case and stats["rows"] > 1
        depth = min(target, capacity)
        active = n if star else depth
        bucket = n if star else 0
        full = int(decline and capacity < target)
        if full:
            edges = 2 * capacity
    if mode == "bits":
        capacity = n if capacity is None else capacity
        extra = f" id_capacity={capacity} fresh_bytes={h} stack_bytes={slots} domain_complete={complete}"
    else:
        i = membership.column(n)[0]
        peak = i + i // 2 if n > 129 else i
        output = r * 32
        k = max(peak, i + max(reserved, h + output))
        extra = (
            f" id_bytes={i} id_peak_bytes={peak} fresh_bytes={h} stack_bytes={slots}"
            f" output_bytes={output} component_peak_bytes={k} domain_complete={complete}"
        )
        if mode == "sparse":
            extra += f" active_peak={active} depth_peak={depth} bucket_peak={bucket} stack_full={full}"
        if mode == "survey":
            known = min(1, n) if stats["arms"] == 2 else 0
            direct = 0 if decline else known
            extra += f" survey_seeks={known} singleton={known} directed={direct}"
    return (
        f"DIAGONAL342 mode={mode} status={status} arms={stats['arms']} candidates={n} scc_bytes={reserved}"
        f" count_seeks=0 fill_seeks=32 edge_seeks={edges} order_seeks={r} rows={r}{extra}\n"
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
        job = dict(block=0, api="ids", arm="I")
        case = c["pressure_empty"]
        marker = event(job, case, True)
        result = p.judge(job, case, dict(status="memory_limit"), None, marker, 1)
        self.assertTrue(result["admissible"])
        self.assertFalse(result["correct"])
        self.assertEqual(result["event"]["status"], "declined")
        high = dict(case, stats=dict(case["stats"], candidates=40960))
        large = event(job, high)
        ok = dict(status="ok", id_rows=0, ids_ns=1)
        over = p.judge(job, high, ok, body([]), large, 1)
        self.assertFalse(over["admissible"])
        self.assertIn("search overlap", over["trace_error"])
        span = dict(job, arm="T")
        self.assertTrue(p.judge(span, high, ok, body([]), event(span, high), 1)["correct"])
        with self.assertRaises(ValueError):
            q.prepare(pressure=127)
        with self.assertRaises(ValueError):
            q.prepare(2, 128)

    def test_marker(self):
        c = q.prepare()[1]
        job = dict(block=0, api="ids", arm="T")
        line = event(job, c["base"])
        self.assertEqual(p.marker(job, c["base"], line)["scc_bytes"], 108)
        for bad in (
            line + line,
            b"",
            line.replace(b"span", b"bits"),
            line.replace(b"108", b"140"),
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


    def test_rank_model(self):
        # The large topological-depth check runs separately in check_inputs.py.
        with self.assertRaises(ValueError):
            q.monotone_returns({(1, 2), (2, 1)})
        with self.assertRaises(ValueError):
            p.experiment(dict(CFG, cycles=0, boundary_depth=8194), BINS)
        with self.assertRaises(ValueError):
            p.experiment(dict(CFG, pressure=40960), BINS)
        edges = {(i, i + 1) for i in range(600)} | {(600, 600)}
        self.assertEqual(q.monotone_returns(edges), {600})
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
        for arm in "ITVK":
            job = dict(api="ids", arm=arm, block=0)
            line = event(job, base)
            found = p.marker(job, base, line)
            self.assertEqual(found["fresh_bytes"], 8)
            self.assertEqual(found["stack_bytes"], 70 if arm == "K" else 80)
            refill = line.replace(b"count_seeks=0", b"count_seeks=32")
            if arm != "I":
                with self.assertRaises(ValueError):
                    p.marker(job, base, refill)
            else:
                self.assertEqual(p.marker(job, base, refill)["count_seeks"], 32)
                with self.assertRaises(ValueError):
                    p.marker(job, base, refill.replace(b"fill_seeks=32", b"fill_seeks=2"))
            for bad in (
                line.replace(b"domain_complete=1", b"domain_complete=0"),
                line.replace(b"stack_bytes=", b"stack_bytes=9"),
                line.replace(b"fresh_bytes=", b"fresh_bytes=7"),
                line.replace(b"domain_complete=1", b"domain_complete=01"),
                line.rstrip() + b" survey_seeks=0",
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
        for arm in "ITVK":
            job = dict(arm=arm, block=0, api="ids")
            marker = p.marker(job, case, event(job, case))
            entries.append(dict(api="ids", case="dense", arm=arm, event=marker))
        self.assertEqual(p.compare_markers(entries), [])
        entries[2]["event"]["edge_seeks"] -= 1
        entries[2]["event"]["fill_seeks"] -= 1
        self.assertEqual(p.compare_markers(entries), [])
        deltas = accounting.probe_deltas(entries)
        self.assertEqual([item["delta"]["total"] for item in deltas], [0, 0, 1, -1])
        self.assertEqual(deltas[2]["delta"]["survey_seeks"], -1)
        for index, field, delta in ((0, "edge_seeks", -1), (2, "edge_seeks", -1),
                                    (2, "fill_seeks", -1), (2, "fill_seeks", 2),
                                    (3, "edge_seeks", -1), (2, "id_bytes", 8), (3, "order_seeks", -1)):
            item = entries[index]["event"]
            item[field] += delta
            self.assertIn(field, [x["field"] for x in p.compare_markers(entries)])
            item[field] -= delta

    def test_routing_constraints(self):
        cases = q.prepare()[1]
        base = cases["base"]
        v = dict(api="ids", arm="V", block=0)
        raw = event(v, base)
        for bad in (raw.replace(b"survey_seeks=1", b"survey_seeks=6"),
                    raw.replace(b"singleton=1", b"singleton=0"),
                    raw.replace(b"singleton=1", b"singleton=6"),
                    raw.replace(b"directed=1", b"directed=11"),
                    raw.replace(b"directed=1", b"directed=0"),
                    raw.replace(b"singleton=1", b"singleton=18446744073709551616"),
                    raw.replace(b"mode=survey", b"mode=sparse")):
            with self.assertRaises(ValueError):
                p.marker(v, base, bad)
        p.marker(v, base, raw.replace(b"directed=1", b"directed=3"))
        for case in (cases["eight"], cases["one_resolved"], cases["no_candidates"]):
            line = event(v, case)
            p.marker(v, case, line)
            with self.assertRaises(ValueError):
                p.marker(v, case, line.replace(b"singleton=0", b"singleton=1"))


def subject_scan(word, objects, survey):
    """Tiny model separating forced seeks from regular subject probes."""
    n = len(word)
    heads = [-1, -1]
    ordinary = extra = 0
    known = {}

    def advance(lane, target):
        if heads[lane] >= target:
            return 0
        while target < n and not word[target] & (1 << lane):
            target += 1
        heads[lane] = target
        return 1

    target = 0
    while target < n:
        ordinary += advance(0, target)
        if heads[0] == target:
            hit = target
        else:
            ordinary += advance(1, target)
            hit = min(heads)
        target = next((i for i in range(hit, n) if (1 << i) & objects), n)
        if hit == target < n:
            if survey:
                extra += advance(0, hit) + advance(1, hit)
            possible = sum(1 << j for j, head in enumerate(heads) if head <= hit)
            known[hit] = 0 if possible == 3 else possible
            target += 1
    return ordinary, extra, known


class Gaps(unittest.TestCase):
    def test_exhaustive_four_ranks(self):
        # Four per-subject membership states and all object masks.
        observed = set()
        for word in product(range(4), repeat=4):
            for objects in range(16):
                ordinary, _, passive = subject_scan(word, objects, False)
                fill, survey, full = subject_scan(word, objects, True)
                expected = {i: (0 if m == 3 else m) for i, m in enumerate(word)
                            if m and (1 << i) & objects}
                self.assertEqual(full, expected)
                self.assertEqual(passive.keys(), full.keys())
                self.assertTrue(all(not route or full[i] == route for i, route in passive.items()))
                self.assertTrue(0 <= ordinary - fill <= survey <= len(full))
                if survey:
                    observed.add(ordinary - fill == survey)
        # Both a fully displaced extra probe and a genuine added cost occur.
        self.assertEqual(observed, {False, True})


class Sparse(unittest.TestCase):
    def setUp(self):
        self.job = dict(name="001", arm="K", api="ids", block=0)
        self.cases = adversary.cases()

    def test_tiny_graph(self):
        shape = adversary.MINI
        data, cases = adversary.prepare(shape)
        summary = adversary.verify(data, shape)
        self.assertEqual(summary["triples"], 62)
        self.assertEqual(list(summary["depth"].values()), [15, 16, 4, 8])
        for damaged in (data + data, data.split(b"\n", 1)[1],
                        data.replace(b"union/join", b"union/stop", 1)):
            with self.assertRaises(ValueError):
                adversary.verify(damaged, shape)
        # On these tiny graphs enumerate reachability instead of relying on a chain formula.
        for name, case in cases.items():
            allowed = {q.iri(label) for label in adversary.LABELS[name]}
            arcs = {(x, y) for x, label, y, _ in map(str.split, data.decode().splitlines()) if label in allowed}
            self.assertEqual(sorted(q.positive(arcs)), case["expected"])
            self.assertEqual(len({x for x, _ in arcs} & {y for _, y in arcs}), case["stats"]["candidates"])
            self.assertEqual(q.check(case, body(case["expected"])), "match")
            decline = name == "cap65536"
            line = event(self.job, case, decline, capacity=min(15, case["stats"]["candidates"]))
            parsed = p.marker(self.job, case, line, 1)
            self.assertEqual(parsed["stack_full"], int(decline))

    def test_challenge_contract_without_large_graph(self):
        row, = matrix.matrix(True)
        self.assertEqual(adversary.size(), 184852)
        self.assertEqual(int(row["triples"]), adversary.size())
        self.assertEqual(int(row["assigned"]), 60)
        self.assertEqual(row["graph_sha256"], "registration")
        self.assertEqual(row["cases_sha256"], q.digest(q.wire(self.cases)))
        self.assertEqual(matrix.configuration(row),
                         dict(CFG, memory_mib=1, cycles=0, scale=0))
        self.assertEqual(len(p.schedule(self.cases, 0)), 12)
        with patch.object(adversary, "prepare", side_effect=AssertionError("must not generate")):
            for key in ("pressure", "cycles", "memory_mib", "threads"):
                wrong = matrix.configuration(row)
                wrong[key] += 1
                with self.assertRaises(ValueError):
                    p.experiment(wrong, BINS)

    def test_charge_and_capacity(self):
        lo, hi = (self.cases[k] for k in ("cap65535", "cap65536"))
        parsed = p.marker(self.job, lo, event(self.job, lo), 1)
        self.assertEqual((parsed["active_peak"], parsed["stack_bytes"]), (65535, 917490))
        self.assertEqual((parsed["scc_bytes"], parsed["component_peak_bytes"]), (936194, 956674))
        with self.assertRaises(ValueError):
            p.marker(self.job, hi, event(self.job, hi), 1)
        declined = event(self.job, hi, True)
        info = p.marker(self.job, hi, declined, 1)
        self.assertEqual((info["stack_full"], info["active_peak"]), (1, 65535))
        facts = accounting.interpretation(info)
        self.assertTrue(facts["at_slot_ceiling"])
        self.assertEqual((facts["stack_capacity"], facts["active_slack"]), (65535, 0))
        below = event(self.job, lo, True, capacity=65000)
        capped = accounting.interpretation(p.marker(self.job, lo, below, 1))
        self.assertFalse(capped["at_slot_ceiling"])
        self.assertEqual(capped["active_slack"], 0)
        for bad in (declined.replace(b"stack_full=1", b"stack_full=2"),
                    declined.replace(b"active_peak=65535", b"active_peak=65534"),
                    declined.replace(b"depth_peak=65535", b"depth_peak=65536"),
                    declined.replace(b"scc_bytes=936194", b"scc_bytes=936180"),
                    declined.replace(b"bucket_peak=0", b"bucket_peak=1"),
                    declined.replace(b"stack_bytes=917490", b"stack_bytes=917489"),
                    declined.replace(b"count_seeks=0", b"count_seeks=1"),
                    declined.split(b" active_peak=")[0],
                    declined.rstrip() + b" survey_seeks=0 singleton=0 directed=0",
                    event(self.job, hi, True, capacity=65536)):
            with self.assertRaises(ValueError):
                p.marker(self.job, hi, bad, 1)
        for name in ("wide64", "wide40960"):
            case = self.cases[name]
            top = event(self.job, case, capacity=65386)
            e = p.marker(self.job, case, top, 1)
            self.assertEqual((e["active_peak"], e["depth_peak"]), (case["depth"], case["depth"]))
            self.assertEqual(e["fresh_bytes"], 22816)
            self.assertEqual(accounting.interpretation(e)["fixed_search_bytes"], 51246)
            self.assertEqual(e["component_peak_bytes"], (1 << 20) - 6)
            with self.assertRaises(ValueError):
                p.marker(self.job, case, event(self.job, case, capacity=65387), 1)

    def test_backlink_and_early_decline(self):
        star = self.cases["star64"]
        line = event(self.job, star)
        value = p.marker(self.job, star, line, 1)
        self.assertEqual([value[k] for k in membership.SPARSE], [64, 2, 64, 0])
        self.assertEqual(value["component_peak_bytes"], 2096)
        for bad in (line.replace(b"bucket_peak=64", b"bucket_peak=65"),
                    line.replace(b"active_peak=64", b"active_peak=2"),
                    line.replace(b"depth_peak=2", b"depth_peak=64"),
                    line.replace(b"stack_full=0", b"stack_full=1")):
            with self.assertRaises(ValueError):
                p.marker(self.job, star, bad, 1)
        raw = (
            b"DIAGONAL342 mode=sparse status=declined arms=3 candidates=350 scc_bytes=0 count_seeks=0"
            b" fill_seeks=710 edge_seeks=0 order_seeks=0 rows=0 id_bytes=0 id_peak_bytes=2016"
            b" fresh_bytes=0 stack_bytes=0 output_bytes=0 component_peak_bytes=2016 domain_complete=0"
            b" active_peak=0 depth_peak=0 bucket_peak=0 stack_full=0"
        )
        case = self.cases["wide64"]
        self.assertEqual(p.marker(self.job, case, raw, 1)["stack_full"], 0)
        with self.assertRaises(ValueError):
            p.marker(self.job, case, raw.replace(b"stack_full=0", b"stack_full=1"), 1)

    def test_full_is_not_api_failure(self):
        name = "cap65536"
        case = self.cases[name]
        job = dict(self.job, order=[name])
        plan = dict(schedule=[job], assigned=1, config=dict(CFG, memory_mib=1, cycles=0, scale=0))
        line = event(job, case, True)
        for raw, rec, group in ((body(case["expected"]), dict(status="ok", id_rows=1), "correct"),
                                (None, dict(status="memory_limit"), "memory_limit"),
                                (None, dict(status="timeout"), "other")):
            score = p.judge(job, case, rec, raw, line, 1)
            self.assertEqual(score["correct"], group == "correct")
            self.assertEqual(score["admissible"], group != "other")
            rows = {job["name"]: [dict(status=rec["status"], **score)]}
            report_ = report.summarize(plan, {name: case}, rows, {}, False)
            counts = report_["diagnostic_admission"]["ids_K"]
            self.assertEqual(counts["stack_full"], 1)
            self.assertEqual(counts["stack_full_" + group], 1)
            self.assertEqual(counts["memory_limit"], group == "memory_limit")
            self.assertEqual(counts["declined_correct"], group == "correct")
            self.assertFalse(report_["timing_evidence"])


class Assignment(unittest.TestCase):
    def test_matrix(self):
        self.assertEqual(tuple(p.ARMS), tuple(p.TREATMENTS))
        self.assertEqual(len(p.LATIN), 12)
        self.assertEqual(p.PREFLIGHT, 12)
        for row in matrix.matrix():
            jobs = p.schedule({"q": {"group": False}}, int(row["cycles"]))
            assigned = 12 * int(row["cases"]) + (len(jobs) - 12) * 22
            self.assertEqual(int(row["assigned"]), assigned)
            self.assertEqual("".join(j["arm"] for j in jobs[:6]), "SUITVK"[::-1])
            self.assertEqual("".join(j["arm"] for j in jobs[6:12]), "SUITVK")

    def test_registration_and_shapes(self):
        ordinary = matrix.matrix()
        self.assertEqual(sum(int(r["assigned"]) for r in ordinary), 8760)
        self.assertEqual(sum(int(r["assigned"]) for r in matrix.matrix(True)), 60)
        for row in ordinary[:2]:
            plan, graph, cases = p.experiment(matrix.configuration(row), BINS)
            self.assertEqual(plan["graph"], row["graph_sha256"])
            self.assertEqual(plan["cases"], row["cases_sha256"])
            self.assertEqual((plan["assigned"], len(plan["schedule"])), (3492, 156))
            timed = sorted(name for name, case in cases.items() if case["group"])
            sets = report.strata(cases, timed)
            self.assertEqual(len(sets["binary_nonempty"]), 9)
            self.assertEqual(sets["binary_empty"], ["no_candidates"])
            self.assertEqual(sets["other_arity"], ["eight"])
        self.assertEqual(len(set(p.LATIN)), 6)
        self.assertEqual(p.LATIN[0], "SUKIVT")

    def test_refuse_unbound(self):
        with TemporaryDirectory(dir=p.HERE) as d:
            root = Path(d)
            for name in ("PATCH.sha256", "SOURCE.sha256"):
                (root / name).write_text("UNBOUND\n")
            with patch.object(p, "HERE", root):
                with self.assertRaisesRegex(ValueError, "unbound"):
                    p.binaries(root, root)
                (root / "PATCH.sha256").write_text("0"*64 + "  treatment.diff\n")
                with self.assertRaisesRegex(ValueError, "unbound"):
                    p.require_bound()

    def test_bind_fresh_copy(self):
        with TemporaryDirectory(dir=p.HERE) as d:
            root = Path(d)
            old, revised = root / "old", root / "revised"
            for name in p.manifest():
                (old / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p.HERE / name, old / name)
            filenames = ["example/cycles/union.rs", "example/cycles/union/span/route.rs"]
            for key in filenames:
                file = root / key
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(key.encode() + b' "sparse" active_peak depth_peak bucket_peak stack_full')
            manifest = root / "changes"
            manifest.write_bytes(b"stale")
            delta = root / "candidate.diff"
            delta.write_text("".join("+++ b/" + k + "\n" for k in filenames))
            args = SimpleNamespace(source_root=root, patch=delta, out=revised, source_manifest=manifest)
            with patch.object(matrix, "ROOT", old), redirect_stdout(StringIO()) as stream:
                with self.assertRaises(ValueError):
                    matrix.bind(args)
                self.assertFalse(revised.exists())
                manifest.write_bytes(matrix.checksums({key: p.sha(root / key) for key in filenames}))
                matrix.bind(args)
                self.assertEqual(stream.getvalue().strip(), p.sha(revised / "SHA256SUMS"))
                with patch.object(p, "HERE", revised):
                    p.require_bound()
                self.assertEqual((revised / "SOURCE.sha256").read_bytes(), manifest.read_bytes())
                self.assertEqual((revised / "PATCH.sha256").read_text(), p.sha(delta) + "  treatment.diff\n")
                self.assertEqual((old / "PATCH.sha256").read_bytes(), (p.HERE / "PATCH.sha256").read_bytes())
                with self.assertRaises(FileExistsError):
                    matrix.bind(args)

    def test_separate_adversary_pin(self):
        with TemporaryDirectory(dir=p.HERE) as d:
            root = Path(d)
            args = SimpleNamespace(work=root, adversary=True, stock_bin=root, patch_bin=root)
            def freeze(cmd, *, check, stdout, stderr):
                self.assertTrue(check)
                cfg = {k: int(cmd[cmd.index("--" + k.replace("_", "-")) + 1])
                       for k in (*p.RANGES, "scale", "pressure", "boundary_depth")}
                subject = Path(cmd[cmd.index("--out") + 1])
                with redirect_stdout(StringIO()) as pin:
                    runner.freeze(SimpleNamespace(stock_bin=root, patch_bin=root, out=subject, **cfg))
                stdout.write(pin.getvalue().encode())
            data, cases = adversary.prepare(adversary.MINI)
            row, = matrix.matrix(True)
            row.update(triples=str(adversary.size(adversary.MINI)), cases_sha256=q.digest(q.wire(cases)))
            verify = adversary.verify
            with ExitStack() as st:
                st.enter_context(patch.object(matrix, "matrix", return_value=[row]))
                st.enter_context(patch.object(adversary, "prepare", return_value=(data, cases)))
                st.enter_context(patch.object(adversary, "verify", side_effect=lambda d: verify(d, adversary.MINI)))
                st.enter_context(patch.object(p, "binaries", return_value=BINS))
                st.enter_context(patch.object(matrix.subprocess, "run", side_effect=freeze))
                out = st.enter_context(redirect_stdout(StringIO()))
                matrix.freeze(args, "seal")
                args.seal = out.getvalue().strip()
                self.assertEqual(args.seal, p.sha(root / "registration.json"))
                saved = p.read((root / "registration.json").read_bytes())
                self.assertEqual(saved["assigned"], 60)
                self.assertEqual([e["name"] for e in saved["profiles"]], ["adversary"])
                with self.assertRaises(ValueError):
                    matrix.freeze(args, "seal")
                args.command, args.adversary = "run", False
                with self.assertRaises(ValueError):
                    matrix.collect(args, "seal")
                self.assertFalse((root / "run.started").exists())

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
        self.assertEqual(plan["assigned"], 3492)
        self.assertEqual(plan["schedule"], p.schedule(dict(reversed(cases.items())), 1))
        for api in p.APIS:
            rows = []
            orders = []
            for b in range(1, 13):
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
            for k in range(0, 12, 2):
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
            for arm, x in zip("SUITVK", [8, 8, 2, 4, 1, 2], strict=True)
        }
        cell = report.estimate(data, range(4), ["q"], True)
        self.assertAlmostEqual(cell["clocks"]["native"]["ratio"]["T_over_K"]["gm"], 2)
        self.assertAlmostEqual(cell["clocks"]["native"]["ratio"]["I_over_T"]["gm"], 0.5)
        self.assertEqual(cell["clocks"]["wall"]["ratio"]["T_over_K"]["gm"], 1)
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
                dict(correct=323, failed=1, unverified=0, blocked=3168, assigned=3492, attempted=324),
            )
            self.assertEqual(result["closed"], 12)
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
                dict(assigned=3492, attempted=3492, blocked=0, unverified=0, correct=3492, failed=0),
            )
            self.assertTrue(result["timing_evidence"])
            for panel in result["timing"].values():
                all_native = panel["overall"]["clocks"]["native"]
                self.assertEqual(len(all_native["ratio"]), 15)
                self.assertEqual(all_native["ratio"]["T_over_K"]["per_block"], [1] * 12)
                self.assertEqual(panel["strata"]["binary_nonempty"]["by_arm"]["V"]["correct"], 108)
            self.assertTrue(result["probe_deltas"])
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
            (out / "156" / "receipt.json").unlink()
            result = report.audit(out, pin, out)
            self.assertFalse(result["timing_evidence"])
            self.assertEqual(result["coverage"]["unverified"], 22)
            (out / "156" / "samples.jsonl").unlink()
            result = report.audit(out, pin, out)
            self.assertEqual(result["coverage"]["blocked"], 22)
            self.assertFalse(result["valid"])


if __name__ == "__main__":
    unittest.main()
