"""A generated graph pair with the same number of changed objects and incidences."""
import contextlib
import io
import json
import os
from pathlib import Path
import unittest

import hdt
from prepare import Case, digest
import reference
import sensitivity
from test_protocol import Fixture
from test_reference import tiny_hdt


class Fragment(unittest.TestCase):
    def test_tree_and_disagreement_fail_closed(self):
        case = Case("fixture", 1, b"SELECT * WHERE { ?x1 ^(<https://e/p>|<https://e/q>)+ ?x2 }")
        tree = b"{T(?x1,I(P(A(<https://e/p>,<https://e/q>))),?x2)}"
        self.assertEqual(sensitivity.Pattern(case.query).tree_hash(), digest(tree))
        with self.assertRaisesRegex(ValueError, "disagreement"):
            sensitivity.classify([case], ["excluded"], set())
        with self.assertRaisesRegex(ValueError, "disagreement"):
            sensitivity.classify([case], ["0" * 64], set())

    def test_empty_walks_require_an_anchor_in_every_component(self):
        p = "<https://e/p>"
        a = "<https://e/a>"

        def classify(body):
            q = ("SELECT * WHERE { " + body + " }").encode()
            pattern = sensitivity.Pattern(q, anchored=True)
            pattern.tree_hash()
            return pattern.support(set())

        for path in (p + "*", p + "?", f"^({p}?)+", f"({p}|{p}*)", f"{p}*/{p}?"):
            with self.subTest(path=path):
                free = f"?x1 {path} ?x2"
                self.assertEqual(classify(free), "unguarded_identity")
                self.assertEqual(classify(f"{free} . ?x3 {p} {a}"), "unguarded_identity")
                self.assertEqual(classify(f"{free} OPTIONAL {{ ?x2 {p} {a} }}"), "optional_nullable")
                for tail in (f"?x2 {p} ?x3", f"?x3 {p} ?x1", f"?x2 {p}* {a}"):
                    self.assertEqual(classify(f"{free} . {tail}"), "anchored_fragment")
                    self.assertEqual(classify(f"{tail} . {free}"), "anchored_fragment")
        for path in (f"{p}*/{p}", f"{p}/{p}?", f"({p}?/{p})+", f"({p}*/{p}|{p})"):
            self.assertEqual(classify(f"?x1 {path} ?x2"), "anchored_fragment")

    def test_reject_outside_fragment(self):
        for body in (b"?x1 ?x2 ?x3", b"?x1 !<https://e/p> ?x2", b"?x1 <https://e/p>* ?x2",
                     b"?x1 (<https://e/p>?)+ ?x2", b"GRAPH ?x3 { ?x1 <https://e/p> ?x2 }",
                     b"?x1 <https://e/p> ?x2 FILTER(BOUND(?x1))", b"{ SELECT * WHERE { ?x1 ?x2 ?x3 } }",
                     b"?x1 <https://e/p> ?x2 } LIMIT 1 #"):
            with self.assertRaises(sensitivity.Excluded):
                sensitivity.Pattern(b"SELECT * WHERE { " + body + b" }").tree_hash()


@unittest.skipUnless(os.getenv("WDBENCH_REFERENCE"), "provide the compiled Java tool")
class GraphPair(Fixture):
    def make_graph(self, changed):
        name = "derived" if changed else "source"
        language = "x-private" if changed else "en"

        def obj(i):
            suffix = str(i) if changed else f"{i:02}"
            return f"<https://e/{name}{suffix}>"

        rows = [f'<https://e/a> <https://e/q> "雪"@{language} .',
                f"<https://e/t> <https://e/l> {obj(3)} .",
                "<https://e/a> <https://e/w> <https://e/a> .",
                "<https://e/s> <https://e/v> <https://e/a> ."]
        rows.extend(f"<https://e/a> <https://e/q> {obj(i)} ." for i in range(3, 57))
        raw = self.root / (name + ".nt")
        raw.write_text("\n".join(rows) + "\n")
        graph = raw.with_suffix(".hdt")
        tiny_hdt(self.tool, raw, graph)
        return graph

    def answers(self, graph, *flags):
        out = self.root / ("view-results" if flags else graph.stem + "-results")
        with contextlib.redirect_stdout(io.StringIO()):
            code = reference.main([str(self.root), str(graph), str(out), *self.config,
                                   "--suite", "full", "--require-complete", *flags])
        self.assertEqual(code, 0)
        return json.loads((out / "reference.json").read_bytes())["answers"]

    def inputs(self):
        self.tool = Path(os.environ["WDBENCH_REFERENCE"])
        self.config = ["--tool", str(self.tool), "--fixture-triples", "58", "--heap-mb", "192"]
        source = self.make_graph(False)
        index = self.root / "foq"
        hdt.main([str(source), str(index), *self.config])
        # ID 1 is shared. Object-only ID 2 has the language tag. ID 3 occurs twice.
        variant = dict(dataset="fixture", variant="invented", expected_triples=58,
                       hdt_sha256=digest(source.read_bytes()),
                       language={"object_id": 2, "from": "en", "to": "x-private"},
                       iri={"prefix": "https://e/derived", "object_ids": list(range(3, 57))})
        mapping = self.root / "mapping.json"
        mapping.write_text(json.dumps(variant))
        return source, index, mapping, variant

    def test_anchored_identity_paths(self):
        source, index, mapping, variant = self.inputs()
        safe = [
            b"<https://e/a> <https://e/w>* ?x1",
            b"?x1 ^<https://e/v>? <https://e/s>",
            b"?x1 (<https://e/w>?)+ <https://e/a>",
            b"?x1 (<https://e/w>*/<https://e/v>) ?x2",
            b"?x1 <https://e/w>* ?x2 . ?x2 <https://e/v> ?x3",
            b"?x1 <https://e/v> ?x2 . ?x3 <https://e/w>? ?x2",
            b"?x1 <https://e/v>* ?x2 . ?x2 <https://e/w>* ?x3 . ?x3 <https://e/w> <https://e/a>",
            b"?x1 (<https://e/v>|<https://e/w>*) ?x1 . ?x1 <https://e/w> ?x2",
            b"?x1 <https://e/v>? ?x1 . <https://e/s> <https://e/v> ?x1",
        ]
        unsafe = [
            b"?x1 <https://e/v>* ?x1",
            b"?x1 <https://e/v>? ?x2",
            b"?x1 (<https://e/v>?)+ ?x2",
            b"?x1 (<https://e/v>|<https://e/w>*) ?x2",
            b"?x1 <https://e/v>* ?x2 . <https://e/s> <https://e/v> ?x3",
            b"?x1 <https://e/v>* ?x2 OPTIONAL { ?x2 <https://e/w> ?x3 }",
            b"<https://e/a> <https://e/q>* ?x1",
        ]
        blocked = [
            b"<https://e/source03> <https://e/v>* ?x1",
            b"?x1 <https://e/w>? <https://e/derived3>",
        ]
        self.patterns(*safe, *unsafe, *blocked)
        target = self.root / "identity"
        with contextlib.redirect_stdout(io.StringIO()):
            sensitivity.main([str(self.root), str(source), str(target), *self.config,
                              "--index", str(index), "--variant", str(mapping), "--anchored"])
        labels = json.loads((target / "cases.json").read_bytes())
        before, after = self.answers(source), self.answers(self.make_graph(True))
        self.assertEqual(after, self.answers(source, "--index", str(index), "--variant", str(mapping)))
        for i in range(1, len(labels) + 1):
            key = f"fixture/{i}"
            if i <= len(safe):
                self.assertEqual(labels[key], "anchored_fragment")
                self.assertEqual(before[key], after[key])
            elif i <= len(safe) + len(unsafe):
                self.assertNotEqual(labels[key], "anchored_fragment")
                self.assertNotEqual(before[key], after[key])
            else:
                self.assertEqual(labels[key], "mapped_constant")
        for path in target.iterdir():
            self.assertNotIn("https://e/", path.read_text())

    def test_checked_mapping_and_counterexamples(self):
        source, index, mapping, variant = self.inputs()
        positive = [b"?x1 <https://e/v> ?x2", b"?x1 <https://e/w> ?x1",
                    b"?x1 <https://e/v> ?x2 . ?x2 <https://e/w> ?x2",
                    b"?x1 ^<https://e/v> ?x2", b"?x1 (<https://e/v>|<https://e/w>) ?x2",
                    b"?x1 <https://e/v>/<https://e/w> ?x2", b"?x1 <https://e/w>+ ?x2",
                    b"?x1 ((<https://e/w>|<https://e/v>)|<https://e/w>)+ ?x2",
                    b"?x1 ^<https://e/w>+ ?x2", b"?x1 ^(<https://e/v>/<https://e/w>)+ ?x2",
                    b"?x1 <https://e/w> ?x2 OPTIONAL { ?x1 <https://e/v> ?x3 }",
                    b"?x1 <https://e/v> ?x2 OPTIONAL { ?x2 <https://e/w> ?x3 OPTIONAL { ?x3 <https://e/w> ?x4 } }",
                    b"<https://e/derived3> <https://e/w> ?x2", b"<https://e/s> <https://e/v> <https://e/a>"]
        affected = [b"?x1 <https://e/q> ?x2", b"?x1 <https://e/l> ?x2", b"?x1 (<https://e/v>|<https://e/q>) ?x2",
                    b"?x1 ^(<https://e/w>/<https://e/q>)+ ?x2",
                    b"?x1 <https://e/w> ?x2 OPTIONAL { ?x1 <https://e/q> ?x3 }",
                    b"?x1 <https://e/q> <https://e/source03>", b"?x1 <https://e/q> <https://e/derived3>"]
        outside = [b"?x1 ?x2 ?x3", b"?x1 <https://e/w>* ?x2", b"?x1 <https://e/w>? ?x2", b"?x1 !<https://e/w> ?x2"]
        self.patterns(*positive, *affected, *outside)
        args = [*self.config, "--index", str(index), "--variant", str(mapping)]
        target = self.root / "audit"
        with contextlib.redirect_stdout(io.StringIO()):
            sensitivity.main([str(self.root), str(source), str(target), *args])
        for path in target.iterdir():
            self.assertNotIn("https://e/", path.read_text())
        report = json.loads((target / "support.json").read_bytes())
        self.assertEqual(report["affected_predicates"], 2)
        self.assertEqual(report["full"]["all"], dict(selected=25, disjoint_positive_fragment=14,
                         affected_predicate=7, nullable_operator=2, variable_predicate=1, other_syntax=1))
        labels = (target / "cases.json").read_bytes()
        self.assertEqual(digest(labels), report["cases_sha256"])
        # Execute only the tiny invented control cases on the two explicit graphs.
        before, after = self.answers(source), self.answers(self.make_graph(True))
        self.assertEqual(after, self.answers(source, "--index", str(index), "--variant", str(mapping)))
        for key, label in json.loads(labels).items():
            self.assertEqual(label == "disjoint_positive_fragment", before[key] == after[key])

        variant["language"]["object_id"] = 1
        mapping.write_text(json.dumps(variant))
        wrong = self.root / "wrong"
        with self.assertRaisesRegex(RuntimeError, "incidence"):
            sensitivity.main([str(self.root), str(source), str(wrong), *args])
        self.assertFalse(wrong.exists())


if __name__ == "__main__":
    unittest.main()
