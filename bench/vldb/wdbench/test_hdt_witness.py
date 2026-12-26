"""Offline witness admission, transport and replay tests. The optional JVM uses only a tiny fixture."""

from base64 import b64encode
from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bench.vldb.wdbench import hdt_witness as witness
from prepare import Case
from worker import embedded


def complete(plan, key):
    control = plan["controls"].get(key, {})
    n = control["typed"][0] if control else plan["targets"][key]["rows"]
    blanks = control.get("blank_nodes", 0) if control else 1
    sample = dict(case=key, status="ok", start=1, wall_ns=2, hdt_ns=1, hdt_rows=n,
                  wire_bytes=n * 40 or 1, json_bytes=n * 70 + 55,
                  query_sha256=plan["query_sha256"][key], typed=control.get("typed", [n, "a" * 64]))
    if blanks:
        sample["blank_nodes"] = blanks
    return sample


def cell(tag, *parts):
    return tag.encode() + b"," + b",".join(b64encode(t.encode()) for t in parts)


def frame(*cells):
    return b" ".join(cells) + b"\n"


class Admission(unittest.TestCase):
    def setUp(self):
        self.plan = witness.parse(witness.PLAN.read_bytes())
        self.data = {k: complete(self.plan, k) for k in self.plan["order"]}

    def replay(self):
        return witness.summarize(list(self.data.values()), self.plan)

    def test_public_pins_and_no_sensitivity_answers(self):
        plan = self.plan
        self.assertEqual(witness.digest(witness.PLAN.read_bytes()), witness.REGISTRATION)
        self.assertEqual(plan["verifier_sha256"], witness.verifier_hashes())
        self.assertEqual(plan["source_sha256"], {
            str(path.relative_to(witness.java.BENCH)): witness.digest(path.read_bytes())
            for path in witness.scope.SOURCES})
        self.assertEqual(len(plan["targets"]), 14)
        self.assertEqual(sum(v["rows"] for v in plan["targets"].values()), 328318)
        self.assertEqual(Counter(plan["prior"].values()), {"client_timeout": 5, "timeout": 9})
        self.assertEqual(Counter(v["source"] for v in plan["controls"].values()),
                         {"jena": 3, "hdt_pairs": 1, "hdt_tail": 6})
        alternate = witness.scope.alternate
        panel = witness.scope.checked(alternate.ROOT / "registration.json", alternate.REGISTRATION)
        self.assertEqual(plan["targets"], panel["targets"])
        for key in panel["order"]:
            self.assertEqual(plan["query_sha256"][key], panel["original_sha256"][key])
            self.assertNotEqual(plan["query_sha256"][key], panel["path_first_sha256"][key])
        report, accepted = self.replay()
        self.assertEqual(report["coverage"], {"isolated": 14})
        self.assertEqual(set(accepted), set(plan["targets"]))

    def test_control_gate_retains_every_target(self):
        self.data["c2rpqs/507"]["blank_nodes"] = 3
        with self.assertRaisesRegex(ValueError, "control gate"):
            self.replay()
        controls = [self.data[k] for k in self.plan["controls"]]
        report, accepted = witness.summarize(controls, self.plan)
        self.assertEqual(report["coverage"], {"unattempted": 14})
        self.assertFalse(accepted)
        with self.assertRaisesRegex(ValueError, "partial"):
            witness.summarize(controls[:-1], self.plan)

    def test_failures_and_wrong_length_have_no_claim(self):
        self.data["c2rpqs/166"].pop("blank_nodes")
        self.data["c2rpqs/508"].update(typed=[1, "f" * 64], hdt_rows=1)
        row = self.data["c2rpqs/169"]
        for field in ("typed", "blank_nodes", "wire_bytes", "hdt_rows", "json_bytes"):
            row.pop(field)
        row["status"] = "timeout"
        report, accepted = self.replay()
        self.assertEqual(report["coverage"], {"missing_blank": 1, "length_mismatch": 1,
                                              "timeout": 1, "isolated": 11})
        self.assertEqual(len(accepted), 11)
        row["typed"] = [0, "0" * 64]
        with self.assertRaisesRegex(ValueError, "refusal"):
            self.replay()

    def test_equal_length_inclusion_is_required(self):
        row = self.data[witness.scope.REFLEXIVE]
        row["typed"][1] = "b" * 64
        report, accepted = self.replay()
        self.assertEqual(report["coverage"], {"inclusion_mismatch": 2, "isolated": 12})
        self.assertNotIn(witness.scope.POSITIVE, accepted)
        row.pop("blank_nodes")
        report, _ = self.replay()
        self.assertEqual(report["coverage"], {"missing_blank": 1, "unpaired": 1, "isolated": 12})

    def test_restarts_must_follow_aborted_requests(self):
        row = self.data["c2rpqs/187"]
        for field in ("hdt_ns", "typed", "blank_nodes", "wire_bytes", "hdt_rows", "json_bytes"):
            row.pop(field)
        row.update(status="client_timeout", aborted=True, worker_exit=None)
        with self.assertRaisesRegex(ValueError, "assignment"):
            self.replay()
        self.data["c2rpqs/329"]["start"] = 2
        self.assertEqual(self.replay()[0]["coverage"], {"isolated": 13, "client_timeout": 1})

    def test_reject_bad_metadata(self):
        for update in (dict(start=True), dict(query_sha256="0" * 64), dict(hdt_ns=3), dict(wall_ns=63 * 10**9),
                       dict(typed=[True, "a" * 64]), dict(json_bytes=0), dict(blank_nodes=False),
                       dict(terms=["sensitive"]), dict(hdt_rows=0), dict(wire_bytes=1 << 26)):
            rows = deepcopy(list(self.data.values()))
            rows[-1].update(update)
            with self.subTest(changed=list(update)), self.assertRaises(ValueError):
                witness.summarize(rows, self.plan)

    def test_strict_projection_and_multiset(self):
        a, b = cell("B", "first"), cell("B", "second")
        obj = cell("L", "café", "fr", "")
        iri = cell("U", "urn:item")
        names = ["x1", "x2", "x3", "x4"]
        x, y = frame(a, iri, a, obj), frame(b, iri, b, obj)
        same = witness.decode(2 * x, 2, names)
        self.assertEqual(same["typed"], witness.decode(2 * y, 2, names)["typed"])
        self.assertNotEqual(same["typed"], witness.decode(x + y, 2, names)["typed"])
        self.assertNotEqual(same["typed"], witness.decode(x, 1, names)["typed"])
        self.assertEqual(witness.decode(frame(a, b, a, obj), 1, names)["status"], "unsupported_bnode")
        for raw, n, columns in ((x, 2, names), (x[:-1], 1, names), (x, 1, names[:-1]), (x, 1, names[::-1]),
                                (b"U,!!!\n", 1, ["x1"]), (b"\n\n", 0, ["x1"])):
            with self.assertRaises(ValueError):
                witness.decode(raw, n, columns)

    def test_narrow_syntax(self):
        fragment = "?x1 <urn:v> ?x2 . ?x1 (<urn:p>/(<urn:q>)*) <urn:t> . "
        self.assertEqual(witness.scope.shape(case(fragment)), "star/2/1/0")
        for bad in (fragment.replace("?x2", "?x3"), fragment.replace("?x2", "?x1"),
                    fragment.replace("<urn:t>", "?x3"), fragment.replace("*", "?"),
                    fragment.replace("<urn:p>", "(<urn:p>)*").replace("(<urn:q>)*", "(<urn:q>)+"),
                    fragment.replace("?x1 (", "?x2 ("), fragment + "FILTER(true) "):
            with self.assertRaises(ValueError):
                witness.scope.shape(case(bad))

    @unittest.skipUnless(os.environ.get("WDBENCH"), "requires pinned private Queries/")
    def test_full_registration_and_mock_cli(self):
        source = Path(os.environ["WDBENCH"])
        plan, _ = witness.registered(source)
        _, jars = witness.java.dependencies()
        meta = dict(registration=witness.REGISTRATION, engine=witness.ENGINE, java="test",
                    syntax=witness.digest(witness.syntax(plan)), classes={k: "b" * 64 for k in witness.REQUIRED},
                    jars=witness.digest(witness.encoded(jars)))
        with TemporaryDirectory() as folder:
            output = Path(folder) / "output"
            index = Path(folder) / "index"
            index.mkdir()
            (index / "receipt.json").write_bytes(b"{}")
            argv = ["hdt_witness", "collect", str(source), str(output),
                    "--tool", "tool", "--store", "store", "--index", str(index)]
            with (patch.object(witness.sys, "argv", argv),
                  patch.object(witness.sys, "stdout", SimpleNamespace(buffer=BytesIO())),
                  patch.object(witness, "verifier_hashes", return_value=plan["verifier_sha256"]),
                  patch.object(witness, "compile_tool", return_value=(["java"], meta)),
                  patch.object(witness, "session", return_value=nullcontext()),
                  patch.object(witness.java, "graph_args", return_value=([], [])),
                  patch.object(witness, "identity", return_value=[]),
                  patch.object(witness, "observe", side_effect=list(self.data.values()))):
                self.assertEqual(witness.main(), 0)
            _, doc = witness.verify(source, output)
            self.assertEqual(set(doc["answers"]), set(plan["targets"]))
            self.assertEqual(doc["blank_node_check"], "isolated-v1")
            path = output / "isolated.json"
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "differs"):
                witness.verify(source, output)
            path.write_bytes(original)
            ledger = output / "samples.jsonl"
            ledger.write_bytes(ledger.read_bytes().rstrip())
            with self.assertRaisesRegex(ValueError, "ledger"):
                witness.verify(source, output)


def case(fragment):
    return Case("c2rpqs", 1, ("SELECT * WHERE { " + fragment + " }").encode())


FIXTURE = """_:a <urn:p> <urn:h1> .
_:a <urn:p> <urn:h2> .
<urn:h1> <urn:p> <urn:h2> .
<urn:u> <urn:p> <urn:t> .
<urn:v> <urn:p> <urn:u> .
<urn:h1> <urn:q> <urn:t> .
<urn:h1> <urn:q> <urn:h2> .
<urn:h2> <urn:q> <urn:t> .
<urn:h2> <urn:q> <urn:h1> .
<urn:t> <urn:s> <urn:h1> .
<urn:h1> <urn:s> <urn:t> .
_:a <urn:val> _:a .
_:a <urn:val> "café"@fr .
<urn:h1> <urn:val> <urn:g1> .
<urn:u> <urn:val> <urn:g2> .
<urn:v> <urn:val> <urn:g3> .
<urn:t> <urn:val> <urn:g4> .
_:a <urn:gate> <urn:yes> .
_:a <urn:linked> _:other .
<urn:fixed> <urn:f> <urn:f1> .
<urn:fixed> <urn:f> <urn:f2> .
_:a <urn:other> <urn:o1> .
_:a <urn:other> <urn:o2> .
_:a <urn:last> <urn:l> .
"""


def fixture_queries():
    star = "?x1 (<urn:p>/(<urn:q>)*) <urn:t> . "
    val = "?x1 <urn:val> ?x2 . "
    fragments = [val + star, val + star.replace("*", "+"),
                 val + star.replace("q>)*", "s>)+"), val + star.replace("<urn:p>", "(<urn:p>)*"),
                 "?x1 <urn:gate> <urn:yes> . " + star,
                 val + "<urn:fixed> <urn:f> ?x3 . " + star,
                 val + "?x1 <urn:other> ?x3 . ?x1 <urn:last> ?x4 . " + star,
                 "?x1 <urn:linked> ?x2 . " + star, "?x1 <urn:missing> ?x2 . " + star]
    return [Case("c2rpqs", i, case(f).query) for i, f in enumerate(fragments, 1)]


def fixture_answers():
    # Enumerated independently. Two routes to h2 through p* are one endpoint,
    # whereas hitting h1 and h2 separately contributes two projected occurrences.
    def uri(name):
        return dict(type="uri", value="urn:" + name)

    a = dict(type="bnode", value="reference-label")
    a_rows = [(a, a), (a, {"type": "literal", "value": "café", "xml:lang": "fr"})]
    h, u = (uri("h1"), uri("g1")), (uri("u"), uri("g2"))
    star = 2 * a_rows + [h, u]
    double = star + [h, (uri("v"), uri("g3")), (uri("t"), uri("g4"))]
    products = [(*r, uri(k)) for r in star for k in ("f1", "f2")]
    wide = [(*r, uri(k), uri("l")) for r in 2 * a_rows for k in ("o1", "o2")]
    linked = [(a, dict(type="bnode", value="second"))] * 2
    return [star, star[:-1], a_rows + [u], double, [(a,)] * 2, products, wide, linked, []]


@unittest.skipUnless(os.environ.get("WDBENCH_WITNESS_TOOL"), "optional local JDK and pinned HDT jars")
class TinyHdt(unittest.TestCase):
    def test_actual_worker_with_explicit_tiny_bags(self):
        cases = fixture_queries()
        plan = witness.parse(witness.PLAN.read_bytes())
        plan.update(order=[c.key for c in cases], syntax={c.key: witness.scope.shape(c) for c in cases})
        with TemporaryDirectory() as folder:
            root = Path(folder)
            java = witness.java
            command, _ = witness.compile_tool(Path(os.environ["WDBENCH_WITNESS_TOOL"]), root, cases, plan)
            graph = root / "fixture.nt"
            graph.write_text(FIXTURE, encoding="utf8")
            adapter = java.SOURCES.parent / "witness/HdtWitnessFixture.java"
            java.execute(root, "adapter", ["javac", "-J-XX:ActiveProcessorCount=1", "--release", "17",
                                           "-cp", command[-2], "-d", root / "classes", adapter])
            raw = java.execute(root, "fixture", [*command[:-1], "HdtWitnessFixture", graph],
                               b"".join(c.query + b"\n" for c in cases))
        proc = SimpleNamespace(stdin=BytesIO(), stdout=BytesIO(raw))
        self.assertEqual(proc.stdout.readline(), f"ready {len(FIXTURE.splitlines())}\n".encode())
        for c, expected in zip(cases, fixture_answers(), strict=True):
            names = sorted(c.variables)
            rows = [dict(zip(names, cells, strict=True)) for cells in expected]
            body = json.dumps(dict(head=dict(vars=names), results=dict(bindings=rows))).encode()
            check = witness.run.check_body(body, set(names), 100_000, len(rows), witness.run.ISOLATED_BNODES)
            frame_meta, frame_body = embedded(proc, c.query, witness.LIMITS["max_bytes"], "hdt")
            self.assertEqual(frame_meta["status"], "ok", c.key)
            got = witness.decode(frame_body, frame_meta["hdt_rows"], names)
            got.pop("json_bytes")
            self.assertEqual(got, check, c.key)
        self.assertEqual(proc.stdout.read(), b"")


if __name__ == "__main__":
    unittest.main()
