"""Independent counts and projections for overlapping edge witnesses."""
import unittest

if __package__:
    from . import path_edges as edges
    from .path_membership import iri
else:
    import path_edges as edges
    from path_membership import iri


class ProjectedEdges(unittest.TestCase):
    def test_bags_and_explicit_column_order(self):
        cases = {name: answer for name, _, answer in edges.cases(edges.graph(128))}
        rows = {name: answer["results"]["bindings"] for name, answer in cases.items()}
        # Each key has exactly ten owners. Adjacent keys share nine of them.
        sparse = [{"i": iri(f"i{(k - j) % 128}"), "x": iri(f"x{k}")} for k in range(2) for j in range(10)]
        for name in ["probe", "flip", "step", "broad"]:
            self.assertCountEqual(rows[name], sparse)
        for name in ["flip", "broad"]:
            self.assertEqual(cases[name]["head"]["vars"], ["x", "i"])
        self.assertCountEqual(rows["objects"], [{"x": r["x"]} for r in sparse])
        self.assertCountEqual(rows["hidden"], [{"i": r["i"]} for r in sparse])
        self.assertCountEqual(rows["alias"], [{"j": r["i"], "x": r["x"]} for r in sparse])
        self.assertCountEqual(rows["subject"], rows["scan"])
        self.assertEqual(len(rows["scan"]), 480)
        self.assertCountEqual(rows["witness"], [{"i": r["i"]} for r in rows["scan"]])
        self.assertEqual(rows["miss"], [])
        self.assertCountEqual(rows["column"], [{"i": iri(f"i{j}")} for j in range(128) for _ in range(10)])
        self.assertEqual(len(cases), 12)


if __name__ == "__main__":
    unittest.main()
