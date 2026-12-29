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
import challenges
import sparse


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
        if arm == "V":
            e.update(survey_seeks=0,singleton=0,directed=0)
    return e


def charge(marker):
    marker["component_peak_bytes"] = max(marker["id_peak_bytes"],
        marker["id_bytes"]+max(marker["scc_bytes"],marker["fresh_bytes"]+marker["output_bytes"]))


def sparse_event(case, witness, marker=None, cap=None):
    if marker is None:
        marker = event("K", "diagnostic", case)
    marker.update(witness["column"])
    if "counters" in witness:
        marker.update(witness["counters"]["K"])
    n = marker["candidates"]
    if cap is None:
        cap = sparse.capacity(n, marker["id_bytes"], 1 << 20)
    marker.update(stack_bytes=14*cap, scc_bytes=sparse.fixed(n)+14*cap, **witness["peaks"])
    if marker["active_peak"] > cap:
        marker.update(status="declined", rows=0, order_seeks=0, output_bytes=0,
                      active_peak=cap, depth_peak=cap, stack_full=1)
    charge(marker)
    return marker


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
            if marker:
                arm = job["arm"]
                witness = witnesses.get(key, {})
                if "counters" in witness:
                    marker.update(witness["counters"][arm])
                if "id_bytes" in marker:
                    marker.update(witness.get("column", {}))
                    if arm == "K":
                        marker = sparse_event(cases[key], witness, marker)
                    charge(marker)
            if marker and profile.get("name") == "adversary" and key != "star64" and arm in "ITV":
                marker.update(dict.fromkeys(rt.CORE+rt.SUFFIX[marker["mode"]],0))
                marker.update(status="declined", arms=3)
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
        good = event("V","diagnostic",template)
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
        self.assertEqual(rt.route("V","diagnostic",early,template,witness,1),"declined")
        for changed in (dict(singleton=1),dict(survey_seeks=1),dict(directed=1),dict(domain_complete=1)):
            with self.assertRaises(ValueError):
                rt.route("V","diagnostic",dict(early,**changed),template,witness,1)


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
        for arm in "TVK":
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
        for arm in "ITV":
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


class Sparse(unittest.TestCase):
    def test_source_binding(self):
        template = (t.HERE/"producer-template.sha256").read_text("ascii")
        kit = {k:h for h,k in (line.split("  ") for line in template.splitlines())}
        with self.assertRaises(ValueError):
            ck.verify_kit(kit, ck.TEMPLATE)
        kit.update({"PATCH.sha256": "a"*64, "SOURCE.sha256": "b"*64})
        def seal():
            return t.digest("".join(f"{v}  {k}\n" for k,v in sorted(kit.items())).encode())
        self.assertEqual(ck.verify_kit(kit, seal())["PATCH.sha256"], "a"*64)
        kit["accounting.py"] = "c"*64
        with self.assertRaises(ValueError):
            ck.verify_kit(kit, seal())

    def test_peaks(self):
        data = {x["case"]: x for x in challenges.budget()}
        self.assertTrue(data["cap65536"]["at_max_slots"]["stack_full"])
        self.assertEqual(data["wide40960"]["search_slack_before_external"], 341970)
        self.assertEqual(data["wide40960"]["direct_floor"]["T"], 1478560)
        self.assertEqual(data["star64"]["at_max_slots"]["bucket_peak"], 64)
        panel = next(ck.panels())
        peaks = panel[4]
        self.assertEqual(peaks["skew"]["peaks"], dict(active_peak=13, depth_peak=2, bucket_peak=13, stack_full=0))
        self.assertEqual(peaks["acyclic"]["peaks"], dict(active_peak=30, depth_peak=30, bucket_peak=0, stack_full=0))

    def test_limit(self):
        import model
        self.assertEqual(model.report()["width_pairs"], 1593)
        self.assertEqual(sparse.capacity(179616, 81920, 1 << 20), 65386)
        self.assertEqual(sparse.capacity(65536, 20480, 1 << 20), 65535)
        self.assertEqual(sparse.capacity(65536, 20480, 1 << 20, 91902), 65535)
        self.assertEqual(sparse.capacity(65536, 20480, 1 << 20, 91903), 65534)
        self.assertEqual(sparse.capacity(1, 40, 71), 0)
        self.assertEqual(sparse.capacity(1, 40, 72), 1)
        self.assertEqual(sparse.sufficient(179616, 16150, 235), 16384)
        self.assertEqual(t.wire(challenges.budget()), (t.HERE/"bounds.json").read_bytes())

    def test_mini(self):
        shape = challenges.MINI
        data = b"".join((" ".join(row)+" .\n").encode() for row in challenges.arcs(shape))
        digests = t.digest(data), t.digest(t.wire(challenges.expected(shape)[0]))
        self.assertEqual(digests, MINI)
        profile = dict(graph_sha256="registration", cases_sha256=MINI[1], triples=62, cases=5)
        cases, answers, _, witnesses = challenges.authenticate(profile, data, shape=shape)
        self.assertEqual(profile["graph_sha256"], MINI[0])
        graph = t.Graph(data)
        for name, labels in challenges.ARMS.items():
            relations = [graph.edges[k] for k in labels]
            hits, n = graph.walk(relations)
            self.assertEqual(n, cases[name]["stats"]["candidates"])
            self.assertEqual(sorted(graph.terms[x] for x in hits), answers[name])
            self.assertEqual(sparse.ranked(graph.ranks(), relations, hits)["peaks"], witnesses[name]["peaks"])
        with self.assertRaises(ValueError):
            challenges.authenticate(profile, data.replace(b"x000001", b"x000002", 1), shape=shape)
        with self.assertRaises(ValueError):
            challenges.authenticate(profile, data + b"\n", shape=shape)
        cases["cap65536"]["depth"] -= 1
        with self.assertRaises(ValueError):
            challenges.authenticate(profile, data, cases, shape)

    def test_sparse_charges(self):
        cases, _, witness = challenges.expected()
        for key, case in cases.items():
            w = witness[key]
            marker = sparse_event(case, w)
            decision = rt.route("K", "diagnostic", marker, case, w, 1)
            self.assertEqual(decision, "declined" if key == "cap65536" else "accepted")
            event = "DIAGONAL342 " + " ".join(f"{k}={marker[k]}" for k in
                       ["mode", "status", *rt.CORE, *rt.SPAN, *rt.SPARSE])
            self.assertEqual(rt.event_from_log(event.encode(), marker), marker)
            for field in ("scc_bytes", "id_bytes", "stack_bytes", "active_peak", "depth_peak",
                          "bucket_peak", "stack_full", "domain_complete"):
                changed = dict(marker)
                changed[field] ^= 1
                with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                    rt.route("K", "diagnostic", changed, case, w, 1)
            if key == "star64":
                continue
            short = sparse_event(case, w, cap=w["depth"]-1)
            self.assertEqual(rt.route("K", "diagnostic", short, case, w, 1), "declined")
            self.assertEqual(short["stack_full"], 1)
            wrong = dict(short, output_bytes=32)
            charge(wrong)
            with self.assertRaises(ValueError):
                rt.route("K", "diagnostic", wrong, case, w, 1)

    def test_fallback_and_refusal(self):
        # Build only a five-case answer/metadata fixture. No large graph or native worker.
        cases, expected, witnesses = challenges.expected()
        profile = ck.profiles(True)[0]
        jobs = ck.schedule(profile, cases)
        panel = (profile, cases, expected, set(cases), witnesses, {}, jobs, None)
        packet = simulated(panel)
        complete = ct.evaluate(packet, panel, "0"*64)
        self.assertTrue(complete["all_correct"], complete["route_errors"])
        self.assertEqual(complete["stack_full"], {"declined_fallback_match": 2})
        self.assertEqual(complete["summary"]["match"], 60)
        http = next(job for job in jobs if job["arm"] == "K" and job["api"] == "http")
        row = next(r for r in packet["rows"] if r[0] == http["name"] and r[2] == "cap65536")
        error = ct.MEMORY + b": test limit"
        code = t.digest(error)
        packet["errors"][code] = base64.b64encode(error).decode("ascii")
        row[3:] = ["memory_limit", None, None, 503, "memory_limit", False, row[9], code, True]
        result = ct.evaluate(packet, panel, "0"*64)
        self.assertTrue(result["admission"])
        self.assertFalse(result["all_correct"])
        self.assertEqual(result["stack_full"], {"declined_fallback_match":1, "declined_api_refusal":1})
        self.assertEqual(result["summary"]["match"], 59)
        self.assertEqual(result["summary"]["refusal"], 1)
        row[9]["active_peak"] -= 1
        result = ct.evaluate(packet, panel, "0"*64)
        self.assertFalse(result["admission"])
        self.assertTrue(result["route_errors"])


MINI = ('6ef7784432a0557e27756916cab49b9cafa2725cfcf1fa7f08a31686b120c79d', '65d99501f8d16737dc1c7ab92aad1f6f25f85ccbbb2e06ecd8efd7d590e01dbb')

if __name__ == "__main__":
    unittest.main()
