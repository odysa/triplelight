"""Closed-form bag checks for independent product controls."""
import unittest

if __package__:
    from . import path_products as products
    from .path_membership import iri
else:
    import path_products as products
    from path_membership import iri


class ProductChecks(unittest.TestCase):
    def test_repeated_projected_edges_and_identity(self):
        graph = products.graph(7, 2)
        rows = {name: data["results"]["bindings"] for name, _, data in products.cases(graph)}
        pairs = [(0, 0), (0, 1), (0, 2), (1, 1), (2, 2)]
        expected = [{"c": iri(c), "i": iri(f"i{i}"), "x": iri(f"x{x}")} for i, x in pairs for c in ("c0", "c1")]
        self.assertCountEqual(rows["object"], expected)
        self.assertCountEqual(rows["subject"], [row for row in expected if row["x"] != iri("x0")])
        self.assertCountEqual(rows["hidden"], [{"c": row["c"], "i": row["i"]} for row in expected])
        self.assertCountEqual(rows["three"], [dict(row, m=iri(f"m{m}")) for m in range(3) for row in expected])
        self.assertEqual(rows["miss"], [])
        for name in ("broad", "skew"):
            self.assertCountEqual(rows[name], [{"c": iri("c0"), "i": iri(f"i{i}"),
                                                 "x": iri(f"x{i}" if name == "broad" else "x0")} for i in range(7)])
        self.assertEqual(len(rows), 7)


if __name__ == "__main__":
    unittest.main()
