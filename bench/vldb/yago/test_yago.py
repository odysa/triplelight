"""Offline checks. No external dependencies, endpoints or dataset files."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile
import zlib

from yago_cases import BELGIUM, BORN, LABEL, NEAR, PAGE, S, SUB, TYPE, XSD, cases, encoded
from yago_graph import SCALES, segments, tier
from yago_oracle import Graph, Literal, count, signature, unary, walk
from yago_reference import canonical, digest, query_file
from yago_source import MEMBERS, RANGES, provenance, read_range, turtle
from yago_splits import CHECKS, explain
from yago_suite import ENGINES, external, reconcile

ARTIFACT = Path(__file__).resolve().parents[2] / "results/system-yago-v1"


def read(path):
    return json.loads(path.read_bytes())


def journal(path):
    return list(map(json.loads, path.read_bytes().splitlines()))


class Source(unittest.TestCase):
    def test_range_digest_and_length(self):
        with TemporaryDirectory() as tmp, patch.dict(RANGES, sample=(0, 2, sha256(b"abc").hexdigest())):
            path = Path(tmp) / "yago-4.5.0.2.sample"
            for data in (b"abcx", b"abd"):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_range(path.parent, "sample", False)
            path.write_bytes(b"abc")
            self.assertEqual(read_range(path.parent, "sample", False), b"abc")

    def test_member_crc_and_digest(self):
        payload = b"valid"
        stream = BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as f:
            f.writestr("yago-schema.ttl", payload)
        raw = stream.getvalue()
        crc, pin = zlib.crc32(payload), sha256(payload).hexdigest()
        for checksum, key in [(crc + 1, pin), (crc, "0" * 64), (None, pin)]:
            with patch.dict(MEMBERS, schema=("sample", 0, len(payload), checksum, key)):
                with self.assertRaises(ValueError):
                    turtle(raw, "schema")
        with patch.dict(MEMBERS, schema=("sample", 0, len(payload), crc, pin)):
            self.assertEqual(turtle(raw, "schema"), payload)

    def test_split_is_nested_and_distinguishes_predicates(self):
        self.assertEqual(tier("schema", LABEL, "de"), "compact")
        self.assertEqual(tier("facts", LABEL, "de"), "multilingual")
        self.assertEqual(tier("facts", LABEL, "ar"), "compact")
        self.assertEqual(tier("facts", PAGE, None), "pages")
        self.assertIsNone(tier("facts", "http://www.w3.org/2000/01/rdf-schema#comment", None))
        groups = segments({"compact": [b"a"], "multilingual": [b"b"], "pages": [b"c"]})
        self.assertEqual(groups["pages"]["sha256"], sha256(b"abc").hexdigest())

    def test_accounting(self):
        manifest = read(ARTIFACT / "manifest.json")
        self.assertEqual(manifest["upstream"], provenance())
        for data in manifest["accounting"].values():
            self.assertEqual(sum(data.values()), 2 * data["source"])
        total = 0
        for label in ("compact", "multilingual", "pages"):
            total += sum(data.get(label, 0) for data in manifest["accounting"].values())
            self.assertEqual(manifest["cumulative"][label]["triples"], total)
        for name, group, size in [("compact", "compact", 299694), ("expanded", "pages", 1001790)]:
            graph = manifest["graphs"][name]
            self.assertLessEqual(manifest["cumulative"][group].items(), graph.items())
            self.assertEqual(graph["triples"], size)
            self.assertEqual(sum(graph["predicates"].values()), size)
            self.assertEqual(sum(graph["objects"].values()), size)


class Equations(unittest.TestCase):
    def test_terms_digests_and_order(self):
        rows = [[Literal("België", "", "nl")], [Literal("+1", XSD + "decimal")]]
        srj = [{"v": {"type": "literal", "value": "België", "xml:lang": "nl"}},
               {"v": {"type": "literal", "value": "+1", "datatype": XSD + "decimal"}}]
        body = json.dumps(dict(head=dict(vars=["v"]), results=dict(bindings=srj * 2)))
        self.assertEqual(signature(["v"], rows * 2), canonical(body, False))
        self.assertEqual(signature(["v"], rows * 2, True), canonical(body, True))
        self.assertNotEqual(signature(["v"], rows), signature(["v"], rows * 2))
        self.assertNotEqual(signature(["v"], rows, True), signature(["v"], rows[::-1], True))
        with self.assertRaises(ValueError):
            signature(["v"], [[]])

    def test_nonempty_cycles(self):
        self.assertEqual(walk({"a": ["b"]}, "a"), {"b"})
        self.assertEqual(walk({"a": ["b"]}, "a", True), {"a", "b"})
        self.assertEqual(walk({"a": ["b"], "b": ["a"]}, "a"), {"a", "b"})

    def test_witnesses_and_literal_membership(self):
        class Lit:
            def __init__(self, value, tag=None):
                self.value, self.language = value, tag
                self.datatype = SimpleNamespace(value=XSD + ("string" if tag else "dateTime"))

        def quad(s, p, o):
            def iri(x):
                return SimpleNamespace(value=x)
            return SimpleNamespace(subject=iri(s), predicate=iri(p), object=o if isinstance(o, Lit) else iri(o))

        triples = [quad("a", SUB, S + "Person"), quad("b", SUB, S + "Person"),
                   quad("u", TYPE, "a"), quad("u", TYPE, "b"), quad("u", BORN, Lit("2000-01-01T00:00:00Z")),
                   quad("u", LABEL, Lit("Belgique", "fr")), quad("v", "urn:other", Lit("Belgium", "en")),
                   quad(BELGIUM, NEAR, BELGIUM)]
        answers = dict(Graph(triples, SimpleNamespace(Literal=Lit)).answers())
        self.assertEqual(answers.keys(), cases().keys())
        self.assertEqual(answers["births-count"], count(2))
        self.assertEqual(answers["birth-labels"], count(2))
        self.assertEqual(answers["duplicates-count"], count(4))
        self.assertEqual(answers["cycles"], unary([BELGIUM, BELGIUM], "x"))
        self.assertEqual(answers["label-targets"][0], 2)
        self.assertEqual(answers["literal-identity"][0], 3)


class Votes(unittest.TestCase):
    def test_queries_locked_before_external_runs(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "compact"
            frozen = query_file(directory)
            self.assertEqual(frozen, digest(ARTIFACT / "expanded" / "queries.json"))
            self.assertEqual(len(cases()), 38)
            self.assertEqual([k for k, q in cases().items() if "ORDER BY" in q], ["ordered-airports"])
            (directory / "queries.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "queries changed"):
                query_file(directory)

    def test_reconcile_both_scales_and_retain_disagreements(self):
        graph = read(ARTIFACT / "manifest.json")["graphs"]
        for name, expected in zip(SCALES, [3, 4]):
            folder = ARTIFACT / name
            manifest = reconcile(folder, graph[name], read(folder / "direct.json"))
            self.assertEqual(encoded(manifest), (folder / "manifest.json").read_bytes())
            self.assertEqual(manifest["cases"], journal(folder / "proof.jsonl"))
            self.assertTrue(all(row["status"] == "ok" for row in manifest["cases"]))
            self.assertEqual(sum(map(len, manifest["exceptions"].values())), expected)
            self.assertEqual(manifest["exceptions"]["arq"]["typed-targets"], "timeout")

    def test_diagnostic_never_replaces_primary(self):
        for name in SCALES:
            folder = ARTIFACT / name
            primary = {(key, row["label"]): row for key in ENGINES
                       for row in journal(folder / (key + ".jsonl"))[1:]}
            header, *probes = journal(folder / "diagnostic.jsonl")
            self.assertEqual(header["nt"], read(folder / "manifest.json")["nt"])
            self.assertEqual(len(probes), 2 * len(CHECKS))
            signatures = {}
            for row in probes:
                key = row["engine"], row["label"]
                self.assertEqual(row["typed"], primary[key]["typed"])
                signatures[key] = row["diagnostic"]
            for label in CHECKS:
                same = signatures["ox", label] == signatures["arq", label]
                self.assertEqual(same, label != "literal-identity")
        cell = {"type": "literal", "value": "sample", "xml:lang": "zh-Hans"}
        body = json.dumps(dict(head=dict(vars=["name"]), results=dict(bindings=[dict(name=cell)])))
        check = explain("labels", body)
        self.assertNotEqual(check["typed"], check["diagnostic"])

    def test_missing_or_unconfirmed_answers(self):
        graph = read(ARTIFACT / "manifest.json")["graphs"]["compact"]
        folder = ARTIFACT / "compact"
        direct = read(folder / "direct.json")
        direct["root"] = count(0)
        result = reconcile(folder, graph, direct)
        self.assertEqual([r["label"] for r in result["cases"] if r["status"] == "reference_error"], ["root"])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "arq.jsonl"
            content = (folder / "arq.jsonl").read_bytes().splitlines()
            for bad in (content[:-1], content[:1] + content[1:][::-1]):
                path.write_bytes(b"\n".join(bad))
                with self.assertRaises(ValueError):
                    external(path, "arq", graph, result["queries_sha256"])


if __name__ == "__main__":
    unittest.main()
