"""Adversarial replay checks. All mock native rows in this file are fabricated for tests."""

import base64
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import captures as ct
import check as ck
import truth as t
import routes as rt


def render(rows):
    def term(v):
        if v.startswith("_:"):
            return dict(type="bnode", value=v[2:])
        return dict(type="uri", value=v[1:-1])
    return t.wire(dict(head=dict(vars=["x"]), results=dict(bindings=[dict(x=term(x)) for x in rows])))


def event(arm, phase, case):
    mode = rt.MODES[arm]
    if not mode or phase != "diagnostic" or case["policy"] in ("off", "observe"):
        return None
    row = case["stats"]
    n = row["candidates"]
    h = rt.hierarchy(n)
    e = dict(mode=mode,status="accepted",arms=row["arms"],candidates=n,scc_bytes=20*n+h,
             count_seeks=0,fill_seeks=int(n>0),edge_seeks=n,order_seeks=row["rows"],rows=row["rows"])
    if arm == "I":
        e.update(id_capacity=n,fresh_bytes=h,stack_bytes=16*n,domain_complete=1)
    else:
        blocks = (n+128)//129
        i = 40 << (blocks-1).bit_length() if blocks else 0
        peak = i+i//2 if blocks>1 else i
        w = 32*row["rows"]
        e.update(id_bytes=i,id_peak_bytes=peak,fresh_bytes=h,stack_bytes=16*n,output_bytes=w,
                 component_peak_bytes=max(peak,i+max(e["scc_bytes"],h+w)),domain_complete=1)
        if arm in ("R","V"):
            e.update(survey_seeks=0,singleton=0,directed=0)
    return e


def simulated(panel):
    profile, cases, expected, orders, witnesses, refs, jobs, _ = panel
    cells, workers, bodies = [], [], {}
    lookup = {}
    for key, terms in expected.items():
        raw = render(terms)
        lookup[key] = t.digest(raw)
        bodies[lookup[key]] = base64.b64encode(raw).decode("ascii")
    for job in jobs:
        workers.append([job["name"], "1"*64, "2"*64, "3"*64, "4"*64])
        for phase, key in ct.assignments(job):
            n = len(expected[key]) if job["api"] == "ids" else None
            marker = event(job["arm"], phase, cases[key])
            if marker and "counters" in witnesses.get(key,{}):
                marker.update(witnesses[key]["counters"][job["arm"]])
                if "id_bytes" in marker:
                    marker["component_peak_bytes"] = max(marker["id_peak_bytes"],
                        marker["id_bytes"]+max(marker["scc_bytes"],marker["fresh_bytes"]+marker["output_bytes"]))
            cells.append([job["name"], phase, key, "ok", lookup[key], n, None, "match", True, marker, None, True])
    return dict(rows=cells, workers=workers, bodies=bodies, issues=[], profile=profile,
                errors={}, plan="0"*64, schedule=t.digest(t.wire(jobs)))


class Algorithm(unittest.TestCase):
    def test_all_directed_graphs(self):
        pairs = list(product(range(3), repeat=2))
        for mask in range(512):
            relation = {(u, v) for k, (u, v) in enumerate(pairs) if mask & 1 << k}
            g = [[b for a, b in relation if a == j] for j in range(3)]
            reverse = [[a for a, b in relation if b == j] for j in range(3)]
            closure = set(relation)
            for _ in range(3):
                closure |= {(u, w) for u, v in closure for y, w in relation if v == y}
            self.assertEqual(t.cycles(g, reverse), {u for u, v in closure if u == v})

    def test_two_state_path(self):
        edges = list(product(range(2), repeat=2))
        for mask in range(256):
            a = [e for k, e in enumerate(edges) if mask & 1 << k]
            b = [e for k, e in enumerate(edges) if mask & 16 << k]
            relation = set(a) | {(x, z) for x, y in b for j, z in b if y == j}
            expected = {x for x, y in relation if x == y or (y, x) in relation}
            self.assertEqual(t.composed(a, b), expected)

    def test_permuted_depth(self):
        # No lexical ordering. The live vertices form a 3 -> 1 -> 0 chain plus an isolated loop.
        graph, back = [[], [0], [2], [1]], [[1], [3], [2], []]
        self.assertEqual(t.longest(graph, back, 2), 3)
        graph[0].append(3)
        back[3].append(0)
        with self.assertRaises(ValueError):
            t.longest(graph, back, 2)

    def test_terms(self):
        left = t.answer(render(["_:A", "_:A", "_:C", t.iri("A")]))
        for right, match in ((["_:Z", "_:Z", "_:Y", t.iri("A")], True),
                             (["_:Z", "_:X", "_:Y", t.iri("A")], False),
                             (["_:Z", "_:Z", "_:Y", t.iri("a")], False)):
            self.assertEqual(t.bag(left) == t.bag(right), match)
        correct = render([t.iri("a")])
        for before, after in ((b'"uri"', b'"literal"'), (b'"x":', b'"x":null,"x":'),
                              (b'"vars":["x"]', b'"vars":["z"]'), (b"example.org", b"exampleXorg")):
            with self.assertRaises(ValueError):
                t.answer(correct.replace(before, after))


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = next(ck.panels())
        cls.fixture = simulated(cls.panel)

    def test_record(self):
        verdict = ct.evaluate(self.fixture, self.panel, "0"*64)
        self.assertTrue(verdict["all_correct"])
        self.assertEqual(verdict["summary"]["match"], 3492)
        self.assertEqual(verdict["summary"]["arq_direct"], 3468)
        self.assertEqual(verdict["summary"]["arq_slice_legal"], 24)

    def test_slices(self):
        _, _, expected, orders, *_ = self.panel
        full = expected["base"]
        scores = [t.score("slice", list(vals), expected, orders) for vals in product(full, repeat=2)]
        self.assertEqual(sum(v["legal"] for v in scores), 20)
        self.assertEqual(sum(v["registered"] for v in scores), 1)
        self.assertFalse(t.score("ordered", expected["ordered"][::-1], expected, orders)["legal"])

    def test_packet_assignment_fields(self):
        for key in ("order", "worker", "digest", "plan", "body", "profile", "missing", "extra"):
            packet = deepcopy(self.fixture)
            rows = packet["rows"]
            if key == "order":
                rows[0], rows[1] = rows[1], rows[0]
            if key == "worker":
                packet["workers"].pop()
            if key == "digest":
                packet["schedule"] = "2"*64
            if key == "plan":
                packet["plan"] = "1"*64
            if key == "body":
                packet["bodies"][rows[0][4]] = "YWJj"
            if key == "profile":
                packet["profile"]["scale"] = True
            if key == "missing":
                rows.pop()
            if key == "extra":
                rows.append(rows[-1])
            with self.assertRaises(ValueError):
                ct.evaluate(packet, self.panel, "0"*64)

    def test_wrong_answer(self):
        for edit in ("wrong", "bad_utf8", "count", "score", "timeout"):
            packet = deepcopy(self.fixture)
            row = next(row for row in packet["rows"] if row[2] == "base" and row[5] is not None)
            if edit == "wrong":
                row[4] = next(r[4] for r in packet["rows"] if r[2] == "swapped")
            if edit == "bad_utf8":
                row[4] = t.digest(b"\xff")
                packet["bodies"][row[4]] = "/w=="
            if edit == "count":
                row[5] = True
            if edit == "score":
                row[8] = 1
            if edit == "timeout":
                row[3:] = ["timeout", None, None, None, "timeout", False, None, None, False]
            answer = ct.evaluate(packet, self.panel, "0"*64)
            self.assertFalse(answer["admission"])
            self.assertEqual(len(answer["exceptions"]), 1)

    def test_jenascope(self):
        p, cases, expected, orders, *_ = self.panel
        with self.assertRaises(ValueError):
            ck.jena("small", dict(p, graph_sha256="0"*64), cases, expected, orders)
        altered = deepcopy(cases)
        altered["slice"]["query"] += " "
        with self.assertRaises(ValueError):
            ck.jena("small", p, altered, expected, orders)

    def test_extract(self):
        p, *_, jobs, _ = self.panel
        job = next(x for x in jobs if x["arm"]=="U" and x["api"]=="http" and not x["block"])
        plan = dict(binaries={"patch":{"http":{"path":"mock"}}}, config=dict(memory_mib=64))
        pin = t.digest(t.wire(plan))
        scratch = "stage/"+job["name"]+"/scratch"
        app = dict(pin=pin,job=job,port=3021,
                   argv=["mock","serve","stage/store","3021","--disk","--no-stats","--cache-mb=32",
                         "--query-memory-mb=64","--query-timeout=10"],
                   env=dict(TL_PATH_UNION_TRACE="1",LC_ALL="C",PATH="/usr/bin:/bin",TMPDIR=scratch,
                            TRIPLELIGHT_SCRATCH_DIR=scratch,TRIPLELIGHT_HOST="127.0.0.1",RAYON_NUM_THREADS="1"))
        rows = [r for r in self.fixture["rows"] if r[0]==job["name"]]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/job["name"]
            target.mkdir()
            (root/"bodies").mkdir()
            for code, text in self.fixture["bodies"].items():
                (root/"bodies"/code).write_bytes(base64.b64decode(text))
            raw = b"".join(t.wire(dict(case=r[2], phase=r[1], body=r[4], record=dict(status="ok"),
                                         score=dict(verdict="match", correct=True, admissible=True), stderr_end=0)) for r in rows)
            receipt = dict(attempted=len(rows), safe=True, admissible=True, forced=False, rc=-15,
                           samples_sha=t.digest(raw), log_sha=t.digest(b""))
            final = dict(pin=pin, closed=1, attempted=len(rows), assigned=len(rows), rechecked=True, admissible=True)
            (root/"start.json").write_bytes(t.wire(dict(pin=pin, output="stage")))
            (root/"final.json").write_bytes(t.wire(final))
            (target/"launch.json").write_bytes(t.wire(app))
            (target/"receipt.json").write_bytes(t.wire(receipt))
            (target/"samples.jsonl").write_bytes(raw)
            (target/"stderr").write_bytes(b"")
            packet = ct.extract(root, p, [job], plan)
            self.assertEqual(packet["issues"], [])
            self.assertEqual(packet["rows"], rows)
            (target/"samples.jsonl").write_bytes(raw+b" ")
            with self.assertRaises(ValueError):
                ct.extract(root, p, [job], plan)
            (target/"samples.jsonl").write_bytes(raw)
            app["env"]["TL_PATH_UNION"] = "compact"
            (target/"launch.json").write_bytes(t.wire(app))
            with self.assertRaises(ValueError):
                ct.extract(root, p, [job], plan)

            (target/"receipt.json").unlink()
            prefix = raw.splitlines(keepends=True)[0] + b"{"
            (target/"samples.jsonl").write_bytes(prefix)
            incomplete = ct.extract(root, p, [job], plan)
            self.assertIn([job["name"], "unverified", 2, t.digest(prefix)], incomplete["issues"])
            self.assertEqual([r[3] for r in incomplete["rows"][:3]], ["unverified"]*2 + ["blocked"])

    def test_boundary(self):
        template = dict(stats=dict(candidates=65535,arms=4,rows=1),depth=2,policy="pressure")
        witness = dict(candidate_count=65535,depth=2)
        good = event("R","diagnostic",template)
        fields = ["mode","status"]+rt.CORE+rt.SPAN+rt.ROUTED
        text = "DIAGONAL342 " + " ".join(f"{k}={good[k]}" for k in fields)
        self.assertEqual(rt.event_from_log(text.encode(),good),good)
        for line in (text+" rows=1",text.replace("rows=1","rows=3"),text+"\n"+text):
            with self.assertRaises(ValueError):
                rt.event_from_log(line.encode(),good)
        early = dict(good)
        early.update({k:0 for k in rt.CORE+rt.SPAN+rt.ROUTED})
        early.update(candidates=3000,arms=4,fill_seeks=3070,id_peak_bytes=20000,
                     component_peak_bytes=20000,status="declined")
        self.assertEqual(rt.route("R","diagnostic",early,template,witness,1),"declined")
        for changed in (dict(singleton=1),dict(survey_seeks=1),dict(directed=1),dict(domain_complete=1)):
            with self.assertRaises(ValueError):
                rt.route("R","diagnostic",dict(early,**changed),template,witness,1)


    def test_pressure_errors_and_successful_fallback(self):
        panel = deepcopy(self.panel)
        panel[1]["base"]["policy"] = "pressure"
        receipt = simulated(panel)
        error = ct.MEMORY + b": synthetic test"
        code = t.digest(error)
        receipt["errors"][code] = base64.b64encode(error).decode()
        for api in ("http", "ids"):
            job = next(j for j in panel[6] if j["arm"] == "S" and j["api"] == api and not j["block"])
            row = next(r for r in receipt["rows"] if r[0] == job["name"] and r[2] == "base")
            failed = api == "http"
            row[3:] = ["memory_limit", None, None, 503 if failed else None, "memory_limit", False,
                       None, code if failed else None, True]
        for arm in "TRV":
            job = next(j for j in panel[6] if j["arm"] == arm and j["api"] == "ids" and not j["block"])
            fallback = next(r for r in receipt["rows"] if r[0] == job["name"] and r[2] == "base")
            e = fallback[9]
            e.update({k:0 for k in rt.CORE+rt.SUFFIX[e["mode"]]})
            e.update(status="declined",arms=2)
        report = ct.evaluate(receipt, panel, "0"*64)
        self.assertTrue(report["admission"])
        self.assertFalse(report["all_correct"])
        self.assertEqual(report["summary"]["refusal"], 2)
        self.assertEqual(report["routes"]["ids/T/declined"], 1)
        self.assertTrue(any(x["route"]=="declined" and x["result"]=="match" for x in report["pressure"]))
        for body in (b"query timed out", b"", b"generic 503"):
            with self.assertRaises(ValueError):
                ct.http_failure("memory_limit", 503, body)
        receipt["errors"][code] = base64.b64encode(b"query timed out").decode()
        with self.assertRaises(ValueError):
            ct.evaluate(receipt, panel, "0"*64)

    def test_new_membership_arms(self):
        case = dict(stats=dict(arms=4, candidates=65536, rows=1), policy="pressure", depth=8194)
        witness = dict(depth=8194, candidate_count=65536)
        for arm in "ITRV":
            good = event(arm, "diagnostic", case)
            h = 8328
            stack = 253496 if arm=="I" else 327680
            q = 4*65536+h+stack
            good.update(stack_bytes=stack, scc_bytes=q)
            if arm!="I":
                good.update(id_bytes=85528, id_peak_bytes=86552, output_bytes=32, component_peak_bytes=85528+q)
            def validate(x):
                return rt.route(arm,"diagnostic",x,case,witness,1)
            self.assertEqual(validate(good),"accepted")
            bad = dict(fresh_bytes=h+8,stack_bytes=0,domain_complete=0,scc_bytes=q-1,
                       candidates=65535,rows=True,mode="compact")
            if arm!="I":
                bad.update(id_bytes=0,id_peak_bytes=85527,output_bytes=16,component_peak_bytes=q)
            else:
                bad.update(id_capacity=65535,count_seeks=2)
            for field,value in bad.items():
                with self.subTest(arm=arm,field=field), self.assertRaises(ValueError):
                    validate(dict(good,**{field:value}))
            short = dict(good,stack_bytes=131104,scc_bytes=q-stack+131104)
            if arm != "I":
                short["component_peak_bytes"] = short["id_bytes"] + short["scc_bytes"]
            with self.assertRaises(ValueError):
                validate(short)
            with self.assertRaises(ValueError):
                rt.route(arm,"first",good,case,witness,1)

    def test_registration(self):
        plans = [dict(name=name,pin=t.digest(name.encode())) for name in ck.PROFILES]
        binaries = {arm:{api:dict(path=arm + api, sha=t.digest((arm + api).encode()))
                         for api in ("ids", "http")} for arm in ("stock", "patch")}
        registered = dict(profiles=plans, assigned=8760, kit="a"*64, binaries=binaries)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"registration.json"
            path.write_bytes(t.wire(registered))
            pin = t.file_hash(path)
            self.assertEqual(len(ck.registration_index(path,pin)["plans"]),10)
            with self.assertRaises(ValueError):
                ck.registration_index(path, "b"*64)
            altered = deepcopy(registered)
            altered["binaries"]["patch"]["http"] = binaries["stock"]["http"]
            path.write_bytes(t.wire(altered))
            with self.assertRaises(ValueError):
                ck.registration_index(path,t.file_hash(path))
            plans.reverse()
            path.write_bytes(t.wire(registered))
            with self.assertRaises(ValueError):
                ck.registration_index(path,t.file_hash(path))

    def test_blocked_coverage(self):
        packet = deepcopy(self.fixture)
        row = packet["rows"][-1]
        row[3:] = ["blocked"] + [None]*8
        result = ct.evaluate(packet,self.panel,"0"*64)
        self.assertEqual(result["summary"]["assigned"],3492)
        self.assertEqual(result["summary"]["attempted"],3491)
        self.assertFalse(result["admission"])
        row[3] = "unverified"
        result = ct.evaluate(packet,self.panel,"0"*64)
        self.assertEqual(result["summary"]["unverified"],1)
        self.assertFalse(result["admission"])


class Proofs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = next(ck.panels(adversary=True))
        cls.fixture = simulated(cls.panel)

    def test_signed_counts(self):
        verdict = ct.evaluate(self.fixture,self.panel,"0"*64)
        self.assertTrue(verdict["all_correct"])
        self.assertEqual(verdict["summary"]["match"],2400)
        self.assertEqual(len(verdict["effects"]),32)
        rows = {(r["case"],r["arm"]):r for r in verdict["effects"] if r["api"]=="ids"}
        # Two orientations with identical answers and 514 directed calls.
        self.assertEqual(rows["pure","R"]["unsaved"],129)
        self.assertEqual(rows["pure_swapped","R"]["unsaved"],0)
        self.assertEqual(rows["overlap","V"]["net_saved"],-257)
        self.assertEqual(rows["overlap","R"]["change"],"tie")
        self.assertEqual(rows["alt","V"]["survey"],rows["alt","V"]["fill_shifted"])
        self.assertEqual(rows["period3","V"]["directed"],224)
        self.assertEqual(rows["period3","V"]["edge_saved"],205)

    def test_optimistic_claims(self):
        for arm,field in (("R","edge_seeks"),("R","fill_seeks"),("V","survey_seeks"),
                          ("V","singleton"),("V","directed"),("I","edge_seeks")):
            packet = deepcopy(self.fixture)
            name = next(j["name"] for j in self.panel[6] if j["arm"]==arm and not j["block"])
            row = next(r for r in packet["rows"] if r[0]==name and r[2]=="alt")
            row[9][field] -= 1
            report = ct.evaluate(packet,self.panel,"0"*64)
            self.assertFalse(report["admission"])
            self.assertTrue(report["route_errors"])

    def test_memory_parity(self):
        packet = deepcopy(self.fixture)
        name = next(j["name"] for j in self.panel[6] if j["arm"]=="R" and not j["block"])
        e = next(r[9] for r in packet["rows"] if r[0]==name and r[2]=="pure")
        e["id_peak_bytes"] += 8
        report = ct.evaluate(packet,self.panel,"0"*64)
        self.assertFalse(report["admission"])
        self.assertTrue(any("id_peak_bytes" in issue["reason"] for issue in report["route_errors"]))
        event = dict(e,id_peak_bytes=e["id_peak_bytes"]-8)
        mismatch, effects = rt.compare({("ids","test"):dict(T=(event,True),R=(e,True))})
        self.assertEqual(mismatch[0]["fields"],["id_peak_bytes"])
        self.assertFalse(effects)

    def test_certificates(self):
        from predict import preserved
        for n in range(1,130):
            patterns = [[0]*n, [1,2,2]*n, [1,2]*n, [0,1,2,0,2]*n]
            for pattern in patterns:
                values = pattern[:n]
                known = {i for i,v in enumerate(values) if v}
                kept = preserved(values)
                self.assertTrue(kept <= known)
                self.assertGreaterEqual(len(kept),(len(known)+3)//4)
                if n<=35:
                    self.assertEqual(known,kept)
                if len(known)==n:
                    self.assertGreaterEqual(len(kept),min(n,56))

    def test_scan(self):
        from predict import scan
        # All 4^6 subject support words, with independent object support.
        for masks in product(range(4),repeat=6):
            subjects = [[8+i for i,m in enumerate(masks) if m & a] for a in (1,2)]
            objects = [[8,9,11,13],[8,10,12]]
            nodes,passive,(before,zero) = scan(subjects,objects,False)
            same,eager,(after,extra) = scan(subjects,objects,True)
            self.assertEqual(nodes,[8+i for i,m in enumerate(masks) if m])
            self.assertEqual(same,nodes)
            self.assertEqual(eager,[m if m!=3 else 0 for m in masks if m])
            self.assertTrue(all(not a or a==b for a,b in zip(passive,eager,strict=True)))
            self.assertTrue(0 <= before-after <= extra <= len(nodes))
            self.assertEqual(zero,0)


if __name__ == "__main__":
    unittest.main()
