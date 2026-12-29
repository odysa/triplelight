"""Isolated algebra, term identity, Jena and captured-response mutation tests."""

from copy import deepcopy
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model as m
import replay as r
import triplelight as tl
import verify as v

PREFIX = "https://example.org/union/"
PROOFS = m.HERE/"evidence"/"02"


def uri(local):
    return "<" + PREFIX + local + ">"


def rows(*cells):
    return m.wire({"head": {"vars": ["x"]}, "results": {"bindings": [{"x": c} for c in cells]}})


class Semantics(unittest.TestCase):
    def test_exhaustive(self):
        nodes = range(1, 4)
        pairs = list(product(nodes, repeat=2))
        for bits in range(1 << len(pairs)):
            relation = {pair for i, pair in enumerate(pairs) if bits & 1 << i}
            closure = set(relation)
            while True:
                extended = closure | {(a, d) for a, b in closure for c, d in closure if b == c}
                if closure == extended:
                    break
                closure = extended
            self.assertEqual(m.reachable(relation), {x for x, y in closure if x == y})
            for target in nodes:
                self.assertEqual(m.reachable(relation, target), {x for x, y in closure if y == target})

    def test_canonical(self):
        named = dict(type="uri", value=PREFIX+"A")
        anon = dict(type="bnode", value="A")
        self.assertEqual(m.srj(rows(named, anon)), [uri("A"), "_:A"])
        self.assertNotEqual(m.bag([uri("A")]), m.bag(["_:A"]))
        self.assertNotEqual(m.bag([uri("A")]), m.bag([uri("a")]))
        self.assertEqual(m.bag(["_:A", "_:B", "_:A"]), m.bag(["_:v", "_:y", "_:y"]))
        self.assertNotEqual(m.sequence(["_:A", "_:B", "_:A"]), m.sequence(["_:v", "_:y", "_:y"]))
        for cell in (dict(type="literal", value=PREFIX+"A"), dict(type="uri", value="urn:u:a"),
                     dict(type="uri", value="https://exampleXorg/union/a"), dict(type="bnode", value=""),
                     dict(type="bnode", value="\ud800"), dict(named, lang="fi"), None):
            with self.assertRaises(ValueError):
                m.srj(rows(cell))
        for body in (b'{"head":{},"head":{}}', b'{"x":NaN}', b'{"x":1e+', b'\xff',
                     rows(named).replace(b'"x":{', b'"x":null,"x":{')):
            with self.assertRaises(ValueError):
                m.srj(body)

    def test_slice(self):
        _, _, expected, mandatory = m.panel(0)
        self.assertEqual(expected["slice"], [uri("m"), uri("u")])
        self.assertEqual(expected["slice_swapped"], [uri("u"), uri("v")])
        legal = 0
        for candidate in product(expected["base"], repeat=2):
            scored = m.score("slice", list(candidate), expected, mandatory)
            legal += int(scored["semantic"])
            self.assertEqual(scored["semantic"], candidate[0] != candidate[1])
            self.assertEqual(scored["registered"], list(candidate) == expected["slice"])
        self.assertEqual(legal, 20)
        for wrong in ([uri("a")], [uri("m"), uri("root")], [uri("v"), uri("v")]):
            self.assertFalse(m.score("slice", wrong, expected, mandatory)["semantic"])
        for key in ("ordered", "base"):
            backward = m.score(key, expected[key][::-1], expected, mandatory)
            self.assertEqual(backward["semantic"], key == "base")
            self.assertFalse(backward["registered"])

    def test_duplicates(self):
        _, _, expected, mandatory = m.panel(0)
        self.assertEqual(m.bag(expected["blank_join"])["blank"], [1, 1, 2])
        self.assertEqual(expected["prebound"].count(uri("a")), 2)
        for key in ("blank_join", "prebound", "blank_mixed"):
            lost = expected[key][:-1]
            self.assertFalse(m.score(key, lost, expected, mandatory)["semantic"])
        self.assertFalse(m.score("blank_join", [uri("anchor"), "_:A", "_:B", "_:C", "_:C2"],
                                 expected, mandatory)["semantic"])


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = r.read_archive(PROOFS/"small-01.json.gz")
        cls.tape = r.read_archive(PROOFS/"small.answers.json.gz")
        cls.pin = r.one(PROOFS/"plans.json")["profiles"]["small"]["pin"]
        cls.reference = r.jena_case(PROOFS, "small-01", dict(scale=1, pressure=0), "strict")
        cls.generated = m.panel(0)

    def test_jena_reject_drift(self):
        for key in ("ledger.tsv", "java.stderr", "bodies/base.srj"):
            files = deepcopy(self.archive["files"])
            files[key] += " "
            with TemporaryDirectory() as tmp:
                path = Path(tmp)/"new"
                r.unpack(path, files)
                with self.assertRaises(ValueError):
                    v.review(path)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"new"
            r.unpack(path, self.archive["files"])
            with self.assertRaises(ValueError):
                v.review(path, mode="legacy")
            with self.assertRaises(ValueError):
                v.review(path, scale=8)
            with self.assertRaises(ValueError):
                v.review(path, pressure=32768)

    def test_jena_reject_substitution(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"new"
            r.unpack(path, self.archive["files"])
            table = (path/"ledger.tsv").read_text().splitlines()
            i = next(i for i, line in enumerate(table) if line.startswith("query\tblank_join\t"))
            fields = table[i].split("\t")
            name = path/"bodies"/"blank_join.srj"
            tampered = name.read_bytes().replace(b'"b2"', b'"b0"')
            self.assertNotEqual(name.read_bytes(), tampered)
            name.write_bytes(tampered)
            fields[4:6] = [m.digest(tampered), str(len(tampered))]
            table[i] = "\t".join(fields)
            (path/"ledger.tsv").write_text("\n".join(table)+"\n")
            context = tl.one(path/"context.json")
            context["receipts"] = v.inventory(path)
            (path/"context.json").write_bytes(m.wire(context))
            result = v.review(path)
            self.assertEqual(result["summary"]["failures"], ["blank_join"])

    def test_jena_explicit_timeouts(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"new"
            r.unpack(path, self.archive["files"])
            table = (path/"ledger.tsv").read_text().splitlines()
            fields = table[2].split("\t")
            (path/"bodies"/(fields[1]+".srj")).write_bytes(b"")
            fields[3:] = ["timeout", m.digest(b""), "0", "org.apache.jena.query.QueryCancelledException"]
            table[2] = "\t".join(fields)
            table[-1] = "end\t1"
            (path/"ledger.tsv").write_text("\n".join(table)+"\n")
            context = tl.one(path/"context.json")
            context.update(receipts=v.inventory(path), exit=1)
            (path/"context.json").write_bytes(m.wire(context))
            result = v.review(path)
            self.assertEqual(result["summary"]["failures"], [fields[1]])
            self.assertEqual(result["summary"]["statuses"]["timeout"], 1)

    def test_capture_reject_drift(self):
        for edit in ("order", "missing", "extra", "body", "worker", "input"):
            tape = deepcopy(self.tape)
            rows = tape["rows"]
            if edit == "order":
                rows[0], rows[1] = rows[1], rows[0]
            if edit == "missing":
                rows.pop(0)
            if edit == "extra":
                rows.append(rows[-1])
            if edit == "body":
                tape["bodies"][rows[0][4]] = "YQ=="
            if edit == "worker":
                tape["seals"].pop()
            if edit == "input":
                tape["graph"] = "a"*64
            with self.assertRaises(ValueError):
                tl.tally(tape, self.pin, self.reference, self.generated)

    def test_capture_answers(self):
        for edit in ("count", "swapped", "blocked", "refusal"):
            tape = deepcopy(self.tape)
            rows = tape["rows"]
            row = next(x for x in rows if x[5] is not None and x[2] == "base")
            if edit == "count":
                row[5] = True
            if edit == "swapped":
                row[4] = next(x[4] for x in rows if x[2] == "swapped")
            if edit in ("blocked", "refusal"):
                row[3:6] = ["blocked" if edit == "blocked" else "memory_limit", None, None]
            result = tl.tally(tape, self.pin, self.reference, self.generated)
            self.assertFalse(result["answer_gate"])
            self.assertEqual(len(result["exceptions"]), 1)

    def test_archive_path(self):
        bad = dict(self.archive["files"], **{"../outside": "x"})
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                r.unpack(Path(tmp)/"new", bad)
            self.assertFalse((Path(tmp)/"outside").exists())


if __name__ == "__main__":
    unittest.main()
