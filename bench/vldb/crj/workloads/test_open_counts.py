"""Independent forward closure and posting cardinalities for the open suite."""
from collections import defaultdict
import hashlib
from pathlib import Path
import tempfile
import unittest

import open_counts as oc


def enumerate_paths(arcs, suffix):
    incoming = defaultdict(set)
    for a, b in arcs:
        incoming[b].add(a)
    domain = {v for pair in arcs | suffix for v in pair}
    reach = set(arcs) | {(v, v) for v in domain}
    for _ in domain:
        reach |= {(s, t) for s, k in reach for a, t in arcs if k == a}
    rows = [(s, k, y) for s, k in reach for u, y in suffix if k == u]
    direct = sum(s == k or (s, k) in arcs for s, k, _ in rows)
    roots = {k for k, _ in suffix if incoming[k]}
    before = [{s for s, k in reach if k == root} for root in roots]
    degrees = [[len(incoming[k]) for k in keys if incoming[k]] for keys in before]
    pivot = sum(map(max, degrees))
    work = dict(visited=sum(map(len, before)), max_visited=max(map(len, before), default=0),
                active_rows=sum(map(len, degrees)), max_active=max(map(len, degrees), default=0),
                pivot_values=pivot, residual_values=sum(map(sum, degrees)) - pivot,
                lower_rows=direct, witnesses=len({(s, k) for s, k, _ in rows}))
    return dict(step=len(arcs), step_keys=len({o for _, o in arcs}), suffix=len(suffix), overlap=len(roots), rows=len(rows), work=work)


class OpenCounts(unittest.TestCase):
    def test_exact_private_witnesses_and_independent_work(self):
        for family in oc.FAMILIES + oc.ORBIT_FAMILIES:
            for n in (2, 3, 7):
                for fanout in (1, 4):
                    with self.subTest(family=family, n=n, fanout=fanout):
                        truth = enumerate_paths(set(oc.steps(family, n)), set(oc.tails(family, n, fanout)))
                        self.assertEqual(oc.expected(family, n, fanout), truth)

    def test_projected_domains_and_repeated_predicates(self):
        for family in oc.PROJECTION_FAMILIES:
            for n in (2, 3, 6):
                for direction in oc.DIRECTIONS:
                    with self.subTest(family=family, n=n, direction=direction):
                        arcs = set(oc.steps(family, n))
                        if family == "repeat":
                            suffix = arcs if direction == "forward" else {(y, x) for x, y in arcs}
                        else:
                            suffix = set(oc.tails(family, n, 3))
                        expected = oc.expected(family, n, 3, direction)
                        sources = {s for s, _ in arcs} & {t for _, t in arcs}
                        edges = sum(s in sources for s, _ in arcs)
                        self.assertEqual(expected.pop("projection"), dict(keys=len(sources), edges=edges))
                        self.assertEqual(expected, enumerate_paths(arcs, suffix))

    def test_freeze_physical_reversal_and_typed_queries(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "one"
            all_families = oc.ALL_FAMILIES
            meta = oc.generate(folder, [4], families=all_families)
            self.assertEqual(meta, oc.generate(Path(tmp) / "two", [4], families=all_families))
            graph = (folder / "graph.nt").read_bytes()
            self.assertEqual(hashlib.sha256(graph).hexdigest(), meta["graph_sha256"])
            self.assertEqual(len(set(graph.splitlines())), meta["triples"])
            self.assertEqual(len(meta["cases"]), 2 * len(all_families))
            relations = defaultdict(set)
            for line in graph.decode().splitlines():
                s, p, o, _ = line.split()
                relations[p].add((s, o))
            for case in meta["cases"]:
                name = case["id"]
                text = (folder / "queries" / (name + ".rq")).read_bytes()
                self.assertEqual(hashlib.sha256(text).hexdigest(), case["query_sha256"])
                self.assertNotIn(b"\n", text)
                self.assertEqual(case["typed"], case["ordered"])
                self.assertEqual(case["typed"][0], 1)
                step = relations[f"<urn:step:{name}>"]
                suffix = step if case["family"] == "repeat" else relations[f"<urn:suffix:{name}>"]
                if b"^" in text:
                    step = {(y, x) for x, y in step}
                expected = dict(case["expected"])
                expected.pop("projection", None)
                self.assertEqual(expected, enumerate_paths(step, suffix))

    def test_refuse_duplicate_or_overflowing_plans_before_writing(self):
        for sizes, fanout in (([1], 1), ([4, 4], 3), ([2], 0), ([1 << 32], 1)):
            with self.assertRaises(ValueError):
                oc.generate(None, sizes, fanout)
