"""The independent runner needs only local, invented fixtures and a prebuilt JVM classpath."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import unittest

import reference
import run
from test_protocol import Fixture, body, iri


class Identity(Fixture):
    def test_unpublished_graph_cannot_become_the_reference(self):
        path = self.root / "input.hdt"
        path.write_bytes(b"$HDTfixture")
        with self.assertRaisesRegex(ValueError, "checksum"):
            reference.identify(path, False)
        self.assertIn("hdt_sha256", reference.identify(path, True))
        path.write_bytes(b"\x1f\x8bcompressed")
        with self.assertRaisesRegex(ValueError, "uncompressed"):
            reference.identify(path, True)


@unittest.skipUnless(os.getenv("WDBENCH_REFERENCE"), "provide classes/ and lib/")
class Reference(Fixture):
    def setUp(self):
        super().setUp()
        self.tool = Path(os.environ["WDBENCH_REFERENCE"])
        self.data = self.root / "graph"
        self.data.mkdir()
        self.source = self.data / "input.nt"
        self.source.write_text(
            '<urn:a> <urn:p> <urn:b> .\n'
            '<urn:a> <urn:p> <urn:c> .\n'
            '<urn:b> <urn:q> "雪\\n\\"ice\\""@en .\n'
            '<urn:b> <urn:q> "0042"^^<http://www.w3.org/2001/XMLSchema#integer> .\n'
            '<urn:a> <urn:anon> _:blank .\n'
        )
        self.hdt = self.data / "fixture.hdt"
        subprocess.run(["java", "-XX:ActiveProcessorCount=2", "-Xmx256m", "-cp",
                        reference.classpath(self.tool), "TinyHdt", self.source, self.hdt],
                       check=True, capture_output=True, timeout=30)

    def collect(self, target, *flags):
        output = self.root / target
        with contextlib.redirect_stdout(io.StringIO()):
            code = reference.main([str(self.root), str(self.hdt), str(output),
                                   "--tool", str(self.tool), "--heap-mb", "256", "--suite", "full",
                                   "--fixture-triples", "5", "--require-complete", *flags])
        for path in output.iterdir():
            self.assertNotIn("urn:", path.read_text())
            self.assertNotIn("SELECT", path.read_text())
            self.assertNotIn("ice", path.read_text())
        self.assertEqual(set(self.data.iterdir()), {self.source, self.hdt})
        return code, json.loads((output / "reference.json").read_text())

    def test_typed_complete_bags(self):
        self.patterns(b"?x1 <urn:p> ?x2 . OPTIONAL { ?x2 <urn:q> ?x3 }",
                      b"{ <urn:a> <urn:p> ?x1 } UNION { <urn:a> <urn:p> ?x1 }",
                      b"<urn:a> <urn:p>+ ?x1 .", b"<urn:a> <urn:p> <urn:b> .",
                      b"<urn:a> <urn:p> <urn:missing> .")
        code, result = self.collect("ref", "--max-rows", "4")
        self.assertEqual(code, 0)
        self.assertEqual(result["coverage"]["all"], {"ok": 5})
        wrong = dict(result, expected_triples=6)
        with self.assertRaisesRegex(ValueError, "graph size"):
            run.reference(self.root / "ref/reference.json", wrong)
        rows = [{"x1": iri("b")}, {"x1": iri("c")}]
        base = {"x1": iri("a"), "x2": iri("b")}
        expected = [
            body(["x1", "x2", "x3"], [
                {**base, "x3": {"type": "literal", "xml:lang": "en", "value": '雪\n"ice"'}},
                {**base, "x3": {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer",
                                "value": "0042"}},
                {"x1": iri("a"), "x2": iri("c")},
            ]),
            body(["x1"], rows * 2), body(["x1"], rows), body([], [{}]), body([], []),
        ]
        self.assertEqual(result["answers"], {f"fixture/{i}": run.canonical(raw, False)
                                             for i, raw in enumerate(expected, 1)})
        if os.getenv("WDBENCH_HTTP") and os.getenv("WDBENCH_IDS"):
            store = self.root / "store"
            subprocess.run([os.environ["WDBENCH_HTTP"], "build-disk", self.source, store, "--build-external"],
                           check=True, capture_output=True, timeout=60)
            with contextlib.redirect_stdout(io.StringIO()):
                status = run.main([str(self.root), str(store), str(self.root / "compare"), "--suite", "full",
                                   "--http", os.environ["WDBENCH_HTTP"], "--ids", os.environ["WDBENCH_IDS"],
                                   "--fixture-triples", "5", "--cache-mb", "16", "--require-complete",
                                   "--reference", str(self.root / "ref/reference.json")])
            self.assertEqual(status, 0)

    def test_unsupported_and_failed_cases_cannot_yield_digests(self):
        self.patterns(b"?x1 <urn:p> ?x2", b"<urn:a> <urn:anon> ?x1", b"?x1 <urn:p>", b"<urn:a> <urn:p> <urn:b>")
        code, result = self.collect("errors", "--max-rows", "1")
        self.assertEqual(code, 2)
        self.assertEqual(result["coverage"]["all"], {"oversized_rows": 1, "unsupported_bnode": 1,
                                                     "syntax": 1, "ok": 1})
        self.assertEqual(set(result["answers"]), {"fixture/4"})
        code, result = self.collect("bytes", "--max-bytes", "1")
        self.assertEqual(code, 2)
        self.assertEqual(result["coverage"]["all"], {"syntax": 1, "oversized_bytes": 3})
        self.assertFalse(result["answers"])

    def test_engine_deadline(self):
        self.patterns(b" ".join(f"?x{i} ?x{i+1} ?x{i+2} .".encode() for i in range(1, 31, 3)))
        code, result = self.collect("expired", "--timeout", ".001")
        self.assertEqual(code, 2)
        self.assertEqual(result["coverage"]["all"], {"timeout": 1})
        self.assertFalse(result["answers"])


if __name__ == "__main__":
    unittest.main()
