"""Untimed checks independent of every Rust traversal and of the generator's DFS."""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from generate import SIZES, canonical, digest, generate


class Workloads(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "tiny"
        self.data = generate(self.root, "tiny", [4])
        self.cases = {c["family"]: c for c in self.data["cases"]}

    def test_cycles_distinguish_missing_facts_from_negative_covers(self):
        sizes = SIZES["cycles"]
        data = generate(self.root.parent / "cycles", "cycles", sizes)
        self.assertEqual(len(data["cases"]), 8*len(sizes))
        for case in data["cases"]:
            family, n = case["family"], case["n"]
            expected = 2 if family in ("cheap-first", "expensive-first") else 0
            if family == "hub-positive":
                expected = 2*n + 1
            self.assertEqual(case["typed"][0], expected)
            self.assertEqual(case["rows"], case["pairs"])
            if family == "hub-missing":
                self.assertEqual(case["pairs"], 2*n)
            elif family == "private-tails":
                self.assertEqual(case["pairs"], n)
            elif family.startswith("hub-"):
                self.assertEqual(case["pairs"], 2*n + 1)

    def test_dependencies_hold_back_decisive_postings(self):
        sizes = SIZES["dependencies"]
        data = generate(self.root.parent / "dependencies", "dependencies", sizes)
        self.assertEqual(len(data["cases"]), 10 * len(sizes))
        for case in data["cases"]:
            family, n = case["family"], case["n"]
            expected = n - (family == "two-cycles-hole")
            self.assertEqual(case["pairs"], expected)
            self.assertEqual(case["rows"], expected * (2 if family.startswith("wheel-") else 1))
            empty = family.startswith("two-cycles") or family.endswith("-closed")
            self.assertEqual(case["typed"][0], 0 if empty else case["rows"])

    def test_truth_from_serialized_edges_and_values(self):
        # Floyd-Warshall, initially *without* the identity relation so
        # nonempty returns require actual cycles (including a self-loop).
        raw = (self.root / "graph.nt").read_bytes()
        self.assertEqual(digest(raw), self.data["graph_sha256"])
        triples = [re.findall("<([^>]+)>", r) for r in raw.decode().splitlines()]
        self.assertEqual(len(triples), self.data["triples"])
        self.assertEqual({p for _, p, _ in triples}, {self.data["predicate"]})
        nodes = {v for a, _, b in triples for v in (a, b)}
        self.assertEqual(len(nodes), self.data["nodes"])
        paths = {(a, b) for a, _, b in triples}
        for k in sorted(nodes):
            before = [a for a, b in paths if b == k]
            after = [b for a, b in paths if a == k]
            paths.update((a, b) for a in before for b in after)
        iris = nodes | {self.data["predicate"]}
        for case in self.data["cases"]:
            q = (self.root / "queries" / (case["id"] + ".rq")).read_bytes()
            self.assertEqual(digest(q), case["query_sha256"])
            iris.update(re.findall("<([^>]+)>", q.decode()))
            head, suffix = q.decode().split(" WHERE { VALUES (")
            names = re.findall(r"\?(\w+)", head)
            self.assertEqual(case["variables"], names)
            bindings, tail = suffix.split(" { ", 1)[1].split(" } ", 1)
            rows = []
            for group in re.findall(r"\(([^()]+)\)", bindings):
                bound = dict(zip(names, re.findall("<([^>]+)>", group), strict=True))
                a = bound["s"] if "s" in bound else tail.split(" ")[0][1:-1]
                b = bound.get("t", a)
                if "^" in tail:
                    a, b = b, a
                if (self.data["predicate"] in tail and (a, b) in paths) or (
                    "*" in tail and a == b and a in nodes
                ):
                    rows.append(bound)
            if " ORDER BY " in tail:
                order = re.findall(r"\?(\w+)", tail.split(" ORDER BY ")[1])
                self.assertEqual(order, names)
                rows.sort(key=lambda r: [r[k] for k in order])
            typed = [{k: dict(type="uri", value=v) for k, v in r.items()} for r in rows]
            doc = json.dumps(dict(head=dict(vars=names), results=dict(bindings=typed))).encode()
            with self.subTest(id=case["id"]):
                self.assertEqual(canonical(doc, False), case["typed"])
                self.assertEqual(canonical(doc, True), case["ordered"])
        self.assertEqual(iris, set(self.data["iris"]))

    def test_geometry_and_duplicates(self):
        column = self.cases["empty-column"]
        self.assertEqual((column["sources"], column["targets"], column["pairs"]), (4, 1, 4))
        self.assertEqual((column["source_degree_sum"], column["target_degree_sum"], column["typed"][0]), (0, 0, 0))
        mixed = self.cases["mixed"]
        self.assertEqual((mixed["pairs"], mixed["typed"][0]), (7, 0))
        self.assertEqual(mixed["typed"], self.cases["mixed-late-center"]["typed"])
        repeated = self.cases["duplicates"]
        self.assertEqual((repeated["rows"], repeated["pairs"], repeated["typed"][0]), (32, 4, 16))
        self.assertEqual(repeated["typed"], self.cases["sorted"]["typed"])
        self.assertNotEqual(repeated["ordered"], self.cases["sorted"]["ordered"])
        self.assertEqual([self.cases[n]["typed"][0] for n in ("nonempty-return", "identity", "absent-link")], [3, 4, 3])

    def test_oracle_coverage(self):
        raw = json.loads((self.root / "graph.json").read_bytes())
        self.assertEqual(len(raw["nodes"]), self.data["nodes"])
        self.assertEqual(len(raw["edges"]), self.data["triples"])
        batches = [json.loads(line) for line in (self.root / "batches.jsonl").read_bytes().splitlines()]
        traced = [r for r in self.data["cases"] if r["eligible"] and r["predicate_known"]]
        for i, (batch, case) in enumerate(zip(batches, traced, strict=True)):
            self.assertEqual(i, case["oracle_index"])
            self.assertEqual(len(batch["pairs"]), case["rows"])
            self.assertEqual(len(set(map(tuple, batch["pairs"]))), case["pairs"])
            self.assertEqual((batch["plus"], batch["inverse"]), (case["plus"], case["inverse"]))

    def test_rectangle_producers_preserve_boolean_counts(self):
        root = self.root.parent / "rectangle"
        data = generate(root, "rectangle", SIZES["rectangle"])
        self.assertEqual(data["triples"], 122)
        cases = {r["id"]: r for r in data["cases"]}
        for n in SIZES["rectangle"]:
            values = cases[f"rectangle-values-{n}"]
            counted = cases[f"rectangle-values-count-{n}"]
            self.assertEqual(values["rows"], n * (n + 1))
            self.assertEqual(values["typed"][0], 2 * n)
            self.assertEqual(counted["typed"][0], 1)
            for metric in ("typed", "ordered"):
                self.assertEqual(cases[f"rectangle-join-{n}"][metric], values[metric])
                self.assertEqual(cases[f"rectangle-join-count-{n}"][metric], counted[metric])
            self.assertIn(b"COUNT(*)", (root / "queries" / f"rectangle-join-count-{n}.rq").read_bytes())

    def test_relay_needs_every_pending_exit_for_negatives(self):
        sizes = SIZES["residuals"]
        data = generate(self.root.parent / "residuals", "residuals", sizes)
        self.assertEqual([(c["family"], c["typed"][0]) for c in data["cases"]],
                         [(name, hits) for n in sizes for name, hits in
                          (("primed-forward", n), ("primed-reverse", n), ("unprimed", n), ("pending-branch", 2*n))])

    def test_first_helpers_survive_lag_and_exercise_both_directions(self):
        sizes = SIZES["assistance"]
        data = generate(self.root.parent / "assistance", "assistance", sizes)
        self.assertEqual([c["typed"][0] for c in data["cases"]],
                         [hits for n in sizes for hits in (2, 2, 2, 1, 0, n, 1, 1, 1)])

    def test_spokes_require_all_the_missing_middle_facts(self):
        sizes = SIZES["spokes"]
        data = generate(self.root.parent / "spokes", "spokes", sizes)
        self.assertEqual([c["typed"][0] for c in data["cases"]],
                         [t for n in sizes for t in (0, 0, 0, n+1, n+1, n+1, 0, 0, n, n, n)])
        for case in data["cases"]:
            self.assertTrue(case["eligible"])

    def test_fan_shapes_and_typed_multiplicities(self):
        n = 128
        data = generate(self.root.parent / "fans", "fans", [n])
        results = {c["family"]: c for c in data["cases"]}
        self.assertEqual(results["singleton"]["typed"][0], n // 8)
        self.assertEqual(results["nullable"]["typed"][0], 5*n)
        self.assertEqual(results["fresh"]["pairs"], 16*n)
        self.assertEqual(results["wide"]["pairs"], 81)
        self.assertEqual(results["subset"]["pairs"], 64)
        self.assertEqual(results["equal"]["typed"][0], 2*n)
        self.assertEqual(results["reverse"]["typed"][0], 2*n)

    def test_frozen_sizes_and_determinism(self):
        self.assertTrue(set(SIZES["train"]).isdisjoint(SIZES["held"]))
        other = self.root.parent / "other"
        self.assertRaises(ValueError, generate, other, "train", SIZES["held"])
        self.assertRaises(ValueError, generate, other, "train", [8, 8])
        self.assertRaises(FileExistsError, generate, self.root, "tiny", [4])
        self.assertEqual(generate(other, "tiny", [4]), self.data)


if __name__ == "__main__":
    unittest.main()
