"""Check emitted SPARQL and answers by exhaustive joins on tiny RDF graphs."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import fixtures
from run_queries import canonical


def iri(value):
    return {"type": "uri", "value": value}


def typed(names, rows):
    payload = dict(head={"vars": names}, results={"bindings": rows})
    return canonical(json.dumps(payload).encode(), False)


def exhaustive(graph):
    triples = [tuple(term[1:-1] for term in line.split()[:3]) for line in graph.read_text().splitlines()]
    if len(set(triples)) != len(triples):
        raise ValueError("duplicate input")
    closure = {(s, t) for s, p, t in triples if p == "urn:edge"}
    nodes = {k for s, _, t in triples for k in (s, t)}
    # Warshall on the full graph, independent of the generator's DFS.
    for pivot in sorted(nodes):
        starts = [s for s, t in closure if t == pivot]
        ends = [t for s, t in closure if s == pivot]
        closure.update((s, t) for s in starts for t in ends)
    subjects = defaultdict(set)
    witness = defaultdict(list)
    for s, p, o in triples:
        subjects[p, o].add(s)
        witness[s, p].append(o)
    sources = subjects["urn:a", "urn:A"] & subjects["urn:b", "urn:B"] & subjects["urn:c", "urn:C"]
    targets = subjects["urn:d", "urn:D"]
    product = [(s, t) for s in sources for t in targets]
    positive = [(s, t) for s, t in product if (s, t) in closure]
    result = {
        "intersection": [(s,) for s in sources],
        "star": [(s,) for s in sources for _ in witness[s, "urn:left"] for _ in witness[s, "urn:star"]],
        "path": positive,
        "weighted": [(s, t) for s, t in positive for _ in witness[s, "urn:left"] for _ in witness[t, "urn:right"]],
        "inverse": [(s, t) for s, t in product if s == t or (t, s) in closure],
    }
    return result, len(triples), len(sources), len(targets), len(sources & targets)


class Fixtures(unittest.TestCase):
    def test_tiny_graph_and_answer_bags(self):
        with TemporaryDirectory() as work:
            for family in fixtures.TRAIN_FAMILIES:
                for n in (1, 9, 23):
                    with self.subTest(family=family, size=n):
                        root = Path(work) / f"{family}-{n}"
                        manifest = fixtures.generate(root, family, n)
                        graph = root / "graph.nt"
                        facts, rows, left, right, overlap = exhaustive(graph)
                        self.assertEqual(manifest, json.loads((root / "manifest.json").read_bytes()))
                        self.assertEqual(manifest["triples"], rows)
                        self.assertEqual(manifest["graph_sha256"], sha256(graph.read_bytes()).hexdigest())
                        self.assertEqual(manifest["overlap"], overlap)
                        self.assertEqual(manifest["demand"]["product"], left * right)
                        self.assertEqual(manifest["demand"]["positive_distinct"], len(facts["path"]))
                        self.assertEqual(manifest["demand"]["weighted_count"], len(facts["weighted"]))
                        self.assertEqual(len({c["id"] for c in manifest["cases"]}), 9)
                        for case in manifest["cases"]:
                            q = (root / "queries" / (case["id"] + ".rq")).read_bytes()
                            self.assertEqual(case["query_sha256"], sha256(q).hexdigest())
                            kind, output = case["id"].split("-")
                            answers = facts[kind]
                            self.assertEqual(case["sources"], left)
                            self.assertEqual(case["expected_count"], len(answers))
                            self.assertEqual(case["positive_distinct"], len(set(answers)))
                            if kind in {"path", "weighted", "inverse"}:
                                self.assertEqual(case["pairs"], left * right)
                                self.assertEqual(case["targets"], right)
                                self.assertEqual(case["rows"], case["left_witnesses"] * case["right_witnesses"]
                                                 if kind == "weighted" else left * right)
                                suffix = b"?s ^<urn:edge>* ?t . }" if kind == "inverse" else b"?s <urn:edge>+ ?t . }"
                                self.assertTrue(q.endswith(suffix))
                            if output == "count":
                                names = ["count"]
                                term = dict(type="literal", value=str(len(answers)),
                                            datatype="http://www.w3.org/2001/XMLSchema#integer")
                                bindings = [{"count": term}]
                            else:
                                names = ["s"] if kind == "intersection" else ["s", "t"]
                                bindings = [{k: iri(v) for k, v in zip(names, pair, strict=True)} for pair in answers]
                            self.assertEqual(case["variables"], names)
                            self.assertEqual(case["typed"], typed(names, bindings))

    def test_interleaved_pairs_and_reproducibility(self):
        with TemporaryDirectory() as work:
            m = [fixtures.generate(Path(work) / str(i), f, 257)
                 for i, f in enumerate(["clustered", "clustered", "interleaved"])]
            self.assertEqual(m[0], m[1])
            self.assertNotEqual(m[0]["graph_sha256"], m[2]["graph_sha256"])
            self.assertEqual(m[0]["triples"], m[2]["triples"])
            self.assertEqual([x["typed"] for x in m[0]["cases"]], [x["typed"] for x in m[2]["cases"]])
            degrees = {c["id"]: c["expected_count"] for c in m[0]["cases"]}
            self.assertGreater(degrees["weighted-count"], degrees["path-count"])

    def test_multiplicity_and_term_type_are_observable(self):
        with TemporaryDirectory() as work:
            manifest = fixtures.generate(Path(work) / "overlap", "overlap", 19)
            results, *_ = exhaustive(Path(work) / "overlap" / "graph.nt")
            self.assertIn((fixtures._source(4), fixtures._source(4)), results["inverse"])
            self.assertNotIn((fixtures._source(4), fixtures._source(4)), results["path"])
            self.assertIn((fixtures._source(0), fixtures._source(0)), results["path"])
            self.assertGreater(max(Counter(results["weighted"]).values()), 1)
            index = {v["id"]: v for v in manifest["cases"]}
            bad = dict(type="literal", value=str(len(results["path"])),
                       datatype="http://www.w3.org/2001/XMLSchema#decimal")
            self.assertNotEqual(index["path-count"]["typed"], typed(["count"], [{"count": bad}]))
            distinct = [{"s": iri(s), "t": iri(t)} for s, t in set(results["weighted"])]
            self.assertNotEqual(index["weighted-select"]["typed"], typed(["s", "t"], distinct))

    def test_invalid_splits_never_emit_a_graph(self):
        with TemporaryDirectory() as work:
            root = Path(work) / "invalid"
            for fam, size, split, salt in [
                ("braid", 3, "train", None), ("braid", 3, "held", None),
                ("dense", 3, "held", "salt"), ("dense", 3, "train", "salt"),
                ("clustered", 0, "train", None), ("skew", True, "train", None),
            ]:
                with self.assertRaises(ValueError):
                    fixtures.generate(root, fam, size, split, salt)
                self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
