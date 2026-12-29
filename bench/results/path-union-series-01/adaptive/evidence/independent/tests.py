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


def render(rows):
    def term(v):
        if v.startswith("_:"):
            return dict(type="bnode", value=v[2:])
        return dict(type="uri", value=v[1:-1])
    return t.wire(dict(head=dict(vars=["x"]), results=dict(bindings=[dict(x=term(x)) for x in rows])))


def simulated(panel):
    profile, cases, expected, orders, witnesses, refs, jobs, _ = panel
    cells, workers, bodies = [], [], {}
    lookup = {}
    for key, terms in expected.items():
        raw = render(terms)
        lookup[key] = t.digest(raw)
        bodies[lookup[key]] = base64.b64encode(raw).decode("ascii")
    for job in jobs:
        workers.append([job["name"], "1"*64, "2"*64])
        for phase, key in ct.assignments(job):
            n = len(expected[key]) if job["api"] == "ids" else None
            cells.append([job["name"], phase, key, "ok", lookup[key], n, None, "match", True, None])
    return dict(rows=cells, workers=workers, bodies=bodies, issues=[], profile=profile,
                plan=ck.enrollment()["plans"][profile["name"]], schedule=t.digest(t.wire(jobs)))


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
        verdict = ct.evaluate(self.fixture, self.panel)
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
                ct.evaluate(packet, self.panel)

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
                row[3:] = ["timeout", None, None, None, "timeout", False, None]
            answer = ct.evaluate(packet, self.panel)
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
        job = jobs[0]
        plan = dict(binaries={"patch": {"http": {"path": "mock"}}}, config=dict(memory_mib=64))
        pin = t.digest(t.wire(plan))
        app = dict(pin=pin, job=job, argv=["mock", "--query-memory-mb=64"],
                   env=dict(TL_PATH_UNION="adaptive", TL_PATH_UNION_TRACE="1"))
        rows = self.fixture["rows"][:len(job["order"])]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/job["name"]
            target.mkdir()
            (root/"bodies").mkdir()
            for code, text in self.fixture["bodies"].items():
                (root/"bodies"/code).write_bytes(base64.b64decode(text))
            raw = b"".join(t.wire(dict(case=r[2], phase=r[1], body=r[4], record=dict(status="ok"),
                                         score=dict(verdict="match", correct=True), stderr_end=0)) for r in rows)
            receipt = dict(attempted=len(rows), safe=True, forced=False, rc=-15,
                           samples_sha=t.digest(raw), log_sha=t.digest(b""))
            final = dict(pin=pin, closed=1, attempted=len(rows), assigned=len(rows), rechecked=True, admissible=True)
            (root/"start.json").write_bytes(t.wire(dict(pin=pin)))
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

    def test_boundary(self):
        shape = dict(candidate_count=65535, rank_bytes=2)
        good = dict(mode="adaptive", status="accepted", candidates=65535, rank_bytes=2,
                    stack_capacity=128, id_capacity=65535, arms=4, rows=1, count_seeks=0,
                    edge_seeks=1, order_seeks=1, fill_seeks=1, domain_complete=1,
                    scc_bytes=2*(3*65535+4*128))
        self.assertEqual(ct.transition("A", good, shape, 1), "accepted")
        for key, value in (("mode", "single"), ("candidates", 65536), ("rank_bytes", 4),
                           ("scc_bytes", 0), ("rows", 0), ("domain_complete", 0), ("rows", True)):
            with self.assertRaises(ValueError):
                ct.transition("A", dict(good, **{key: value}), shape, 1)
        partial = dict(good, candidates=3000, id_capacity=2999, rank_bytes=0, stack_capacity=0,
                       domain_complete=0, status="declined", rows=0, edge_seeks=0, order_seeks=0, scc_bytes=0)
        self.assertEqual(ct.transition("A", partial, shape, 1), "declined")
        with self.assertRaises(ValueError):
            ct.transition("A", dict(partial, domain_complete=1), shape, 1)
        trace = "DIAGONAL342 " + " ".join(f"{k}={v}" for k, v in good.items())
        self.assertEqual(ct.boundary_event(trace.encode(), good), good)
        with self.assertRaises(ValueError):
            ct.boundary_event(trace.encode(), dict(good, rows=0))
        with self.assertRaises(ValueError):
            ct.boundary_event((trace+" rows=1").encode(), good)


if __name__ == "__main__":
    unittest.main()
