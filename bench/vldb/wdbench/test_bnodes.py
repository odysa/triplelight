"""Exact isolated blank-node checks on unordered typed bags."""
import contextlib
import io
from itertools import combinations_with_replacement, permutations, product
import json
import os
from pathlib import Path
import subprocess
import unittest

import hdt
import reference
import run
from test_protocol import Fixture, body, iri
from test_reference import tiny_hdt


def blank(value):
    return {"type": "bnode", "value": value}


def check(rows):
    return run.check_body(body(["a", "b"], rows), {"b", "a"}, 100, len(rows), "isolated-v1")


class Equivalence(Fixture):
    def test_all_small_multisets_against_permutations(self):
        # Independently enumerate all six label permutations. Different
        # templates encode unbound cells, repeats, and two distinct RDF types.
        def encode(shape, label):
            node = blank(f"n{label}")
            return [{"a": node}, {"a": node, "b": node}, {"b": node, "a": iri("x")},
                    {"a": {"type": "literal", "value": "urn:x"}, "b": node}][shape]

        signatures, classes = {}, {}
        templates = list(product(range(4), range(3)))
        for size in range(1, 5):
            for bag in combinations_with_replacement(templates, size):
                exact = min(tuple(sorted((kind, p[x]) for kind, x in bag)) for p in permutations(range(3)))
                result = check([encode(*item) for item in reversed(bag)])
                self.assertEqual(result["blank_nodes"], len({x for _, x in bag}))
                digest = result["typed"][1]
                self.assertEqual(signatures.setdefault(exact, digest), digest)
                self.assertEqual(classes.setdefault(digest, exact), exact)

    def test_default_and_incomplete_results_remain_unverified(self):
        x = blank("private")
        self.assertEqual(run.check_body(body(["a"], [{"a": x}]), {"a"}, 10, 1),
                         {"status": "unsupported_bnode"})
        self.assertEqual(check([{"a": x}, {"a": x, "b": blank("other")}]), {"status": "unsupported_bnode"})
        for invalid in [blank(""), dict(x, datatype="urn:bad")]:
            self.assertEqual(check([{"a": invalid}]), {"status": "invalid_answer"})
        ordinary = [{"b": iri("x")}, {}, {"a": iri("x")}]
        self.assertEqual(check(ordinary)["typed"], run.canonical(body(["b", "a"], ordinary), False))

    def test_receipt_policy_must_match(self):
        path = self.root / "reference.json"
        base = dict(dataset="fixture", source_commit="pinned", query_sha256={}, answers={})
        opt_in = dict(base, blank_node_check="isolated-v1")
        for ref, candidate in [(base, opt_in), (opt_in, base)]:
            path.write_text(json.dumps(ref))
            with self.assertRaisesRegex(ValueError, "blank-node protocol"):
                run.reference(path, candidate)


@unittest.skipUnless(all(os.getenv(k) for k in ("WDBENCH_REFERENCE", "WDBENCH_HTTP", "WDBENCH_IDS")),
                     "provide both engines and the Java classpath")
class Consensus(Fixture):
    def test_different_source_labels_agree_across_four_execution_paths(self):
        def graph(name, labels):
            source = self.root / (name + ".nt")
            rows = [f"<urn:{s}> <urn:p> _:{label} ." for s, label in zip("abc", labels)]
            rows += [f'_:{label} <urn:q> "same"@en .' for label in labels]
            rows.append(f'_:{labels[0]} <urn:q> "extra"@en .')
            source.write_text("\n".join(rows) + "\n")
            return source

        self.patterns(b"?x1 ?x2 ?x3", b"?x1 <urn:p> ?x2 . OPTIONAL { ?x2 <urn:q> ?x3 }",
                      b"?x1 <urn:p> ?x2 . ?x1 <urn:p> ?x3", b"?x1 <urn:p> ?x2 . ?x3 <urn:p> ?x4")
        tool = Path(os.environ["WDBENCH_REFERENCE"])
        source, index, store = (self.root / k for k in ("source.hdt", "index", "store"))
        tiny_hdt(tool, graph("java", ["jn0", "jn1", "jn2"]), source)
        http, ids = os.environ["WDBENCH_HTTP"], os.environ["WDBENCH_IDS"]
        subprocess.run([http, "build-disk", graph("rust", ["tl9", "tl1", "tl2"]), store, "--build-external"],
                       check=True, capture_output=True, timeout=60)
        options = ["--tool", str(tool), "--heap-mb", "256", "--fixture-triples", "7"]
        hdt.main([str(source), str(index), *options])
        common = ["--isolated-bnodes", "--suite", "full", "--require-complete"]

        def collect(name, *flags):
            target = self.root / name
            with contextlib.redirect_stdout(io.StringIO()):
                rc = reference.main([str(self.root), str(source), str(target), *options, *common, *flags])
            self.assertEqual(rc, 2)
            return json.loads((target / "reference.json").read_text())

        direct = collect("direct")
        mapped = collect("indexed", "--index", str(index))
        self.assertEqual(direct["answers"], mapped["answers"])
        self.assertEqual(mapped["coverage"]["all"], {"ok": 3, "unsupported_bnode": 1})
        self.assertEqual([mapped["answers"][f"fixture/{i}"][0] for i in (1, 2, 3)], [7, 4, 3])
        output = self.root / "checked"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = run.main([str(self.root), str(store), str(output), *common, "--http", http,
                           "--ids", ids, "--fixture-triples", "7", "--cache-mb", "16",
                           "--reference", str(self.root / "indexed/reference.json")])
        self.assertEqual(rc, 2)
        totals = json.loads((output / "coverage.json").read_text())["all"]
        for mode in ("http", "ids"):
            self.assertEqual(totals[f"{mode}.reference.match"], 3)
            self.assertEqual(totals[f"{mode}.unsupported_bnode"], 1)
        self.assertEqual(totals["cross_mode.agree"], 3)
        for line in (output / "samples.jsonl").read_text().splitlines():
            sample = json.loads(line)
            if sample["status"] == "ok":
                self.assertEqual(sample["blank_nodes"], 3)
            else:
                self.assertNotIn("typed", sample)
