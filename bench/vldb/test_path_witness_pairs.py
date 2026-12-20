"""Hand-counted path, companion and projection multiplicities."""
from collections import Counter
import unittest

if __package__:
    from . import path_witness_pairs as pairs
    from .path_membership import iri
else:
    import path_witness_pairs as pairs
    from path_membership import iri


class PairChecks(unittest.TestCase):
    def test_cycles_repeated_keys_and_independent_runs(self):
        answers = {n: answer["results"]["bindings"] for n, _, answer in pairs.cases(pairs.graph(32))}
        starts = [("i0", "x0"), ("i0", "x1"), ("i0", "x2"),
                  ("i1", "a"), ("i1", "x1"), ("i2", "x2")]
        hits = [{"i": iri(i), "m": iri(m), "x": iri(x)} for i, x in starts for m in ("a", "b")]
        self.assertCountEqual(answers["edge"], hits)
        self.assertCountEqual(answers["scalar"], hits)
        self.assertCountEqual(answers["product"], [dict(row, j=iri(f"i{n}")) for row in hits for n in range(32)])
        self.assertEqual({k: len(rows) for k, rows in answers.items()}, {
            "edge": 12, "subject": 6, "both": 28, "peer": 28, "hidden": 28, "reverse": 12,
            "disjoint": 0, "scalar": 12, "product": 384, "once": 6, "small": 6, "hub": 64, "broad": 33,
            "near": 3, "late": 3, "late_hidden": 3,
        })
        self.assertCountEqual(answers["near"], answers["late"])
        self.assertCountEqual(answers["late_hidden"], [{"i": iri("i0"), "x": iri("a")},
                              *[{"i": iri("i1"), "x": iri("branch")}] * 2])
        hidden = Counter((r["i"]["value"], r["y"]["value"]) for r in answers["hidden"])
        self.assertEqual(sorted(hidden.values()), [2, 4, 4, 6, 6, 6])

    def test_coverage_rejects_dense_probes_and_missed_sparse_probes(self):
        def result(probed):
            return {"plan": ["strategy=path-source-probe", "strategy=path-sources"] if probed else []}
        pairs.coverage({"edge": result(True), "hub": result(False), "broad": result(False)})
        with self.assertRaisesRegex(RuntimeError, "late"):
            pairs.coverage({"late": result(True)})
        for name, wrong in [("edge", False), ("hub", True), ("broad", True)]:
            with self.assertRaisesRegex(RuntimeError, name):
                pairs.coverage({name: result(wrong)})


if __name__ == "__main__":
    unittest.main()
