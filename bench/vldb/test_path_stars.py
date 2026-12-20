"""Independent multiplicities for both leaf orders and the second test."""
import unittest

if __package__:
    from . import path_stars as stars
    from .path_membership import iri
else:
    import path_stars as stars
    from path_membership import iri


class StarChecks(unittest.TestCase):
    def test_complete_runs(self):
        graph = stars.graph(7)
        rows = {name: data["results"]["bindings"] for name, _, data in stars.cases(graph)}
        keys = [(0, 0), (0, 1), (0, 2), (1, 1), (2, 2)]
        first = [{"i": iri(f"s{i}"), "x": iri(f"x{x}")} for i, x in keys]
        self.assertCountEqual(rows["forward"], first)
        self.assertCountEqual(rows["backward"], first)

        def groups(leaves):
            return [dict(row, y=iri(f"y{y}")) for row, (i, _) in zip(first, keys, strict=True) for y in leaves[i]]

        outer = groups([[0, 1, 2], [1], [0, 2]])
        self.assertCountEqual(rows["outer"], outer)
        self.assertCountEqual(rows["inner"], groups([[0, 1], [1], [2]]))
        self.assertCountEqual(rows["hidden"], [{"i": r["i"], "y": r["y"]} for r in outer])
        self.assertCountEqual(rows["center"], [r for r in outer if r["i"] != iri("s1")])
        self.assertEqual(rows["miss"], [])
        for name in ["double", "late"]:
            self.assertCountEqual(rows[name], groups([[1, 2], [1], [2]]))
        self.assertCountEqual(rows["wide"], groups([[1, 2], [], []]))
        self.assertCountEqual(rows["broad"], [{"i": iri(f"s{i}"), "x": iri(f"x{i}")} for i in range(7)])
        self.assertCountEqual(rows["hub"], [{"i": iri(f"s{i}"), "x": iri("x0")} for i in range(7)])
        self.assertEqual(len(rows), 12)


if __name__ == "__main__":
    unittest.main()
