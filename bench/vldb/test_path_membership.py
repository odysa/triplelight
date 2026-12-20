"""Check the generated property path oracle without running a server."""
from collections import Counter, defaultdict
import unittest

if __package__:
    from . import path_membership as pm
else:
    import path_membership as pm


class Membership(unittest.TestCase):
    def test_reverse_oracle_against_each_forward_walk(self):
        edges = pm.graph(9, 12, 3)
        vertices = {"absent"} | {x for a, _, b in edges for x in (a, b)}
        for predicate in ("local", "route", "dense", "wide", "missing"):
            adjacency = defaultdict(set)
            for x, p, y in edges:
                if p == predicate:
                    adjacency[x].add(y)
            from_source = {}
            for x in vertices:
                reached = set()
                frontier = list(adjacency[x])
                while frontier:
                    current = frontier.pop()
                    if current not in reached:
                        reached.add(current)
                        frontier.extend(adjacency[current])
                from_source[x] = reached
            for target in vertices:
                wanted = {x for x in vertices if target in from_source[x]}
                self.assertEqual(pm.reaches(edges, predicate, target, False), wanted)
                self.assertEqual(pm.reaches(edges, predicate, target, True), wanted | {target})

    def test_full_answers_and_hidden_multiplicity(self):
        edges = pm.graph(128, 96, 192)
        self.assertEqual(len(edges), 2679)
        rows = {k: r["results"]["bindings"] for k, _, r in pm.cases(edges)}
        self.assertEqual({k: len(v) for k, v in rows.items()}, {
            "single_dense": 0, "single_direct": 1, "single_miss": 0,
            "route": 54, "star": 55, "inverse": 54, "reversed": 54,
            "sequence": 54, "edge": 182, "missing": 0, "dense": 0,
            "local": 10, "quick": 147, "repeated": 128,
        })
        for k in ("inverse", "reversed"):
            self.assertCountEqual(rows[k], rows["route"])
        sequence = rows["sequence"]
        self.assertTrue(all(set(row) == {"item"} for row in sequence))
        multiplicity = Counter(row["item"]["value"] for row in sequence)
        self.assertEqual(multiplicity[pm.NS + "r0"], 2)
        self.assertCountEqual(sequence, [{"item": row["item"]} for row in rows["route"]])

    def test_check_requires_matching_inputs_and_bags(self):
        answer = [1, "a" * 64]
        inputs = dict(manifest_sha256="b" * 64, query_sha256={"route": "c" * 64})
        oracle = dict(inputs, answers={"route": answer})
        report = dict(inputs, queries={"route": dict(answer=answer)})
        pm.verify(oracle, report)
        for change in [dict(query_sha256={}), dict(manifest_sha256="d" * 64), dict(queries={}),
                       dict(queries={"route": dict(answer=[1, "e" * 64])})]:
            with self.assertRaises(RuntimeError):
                pm.verify(oracle, dict(report, **change))


if __name__ == "__main__":
    unittest.main()
