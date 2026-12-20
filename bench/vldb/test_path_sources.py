"""Independent cardinality and multiplicity checks for the source controls."""
import unittest

if __package__:
    from . import path_sources as sources
    from .path_membership import iri
else:
    import path_sources as sources
    from path_membership import iri


class SourceChecks(unittest.TestCase):
    def test_repeated_sources_and_hidden_terms(self):
        graph = sources.graph(17, 3)
        rows = {name: data["results"]["bindings"] for name, _, data in sources.cases(graph)}
        inputs = [(f"i{i}", f"s{i:03}_{j:02}") for i in (0, 16) for j in range(2)] + [("i0", "first")]
        matches = [{"i": iri(i), "x": iri(x), "m": iri(k)} for i, x in inputs for k in ("first", "second")]
        for name in ("only", "connected", "link", "reverse"):
            self.assertCountEqual(rows[name], matches, name)
        self.assertEqual(len(rows["optional"]), 4)
        self.assertEqual(len(rows["control"]), 51)
        self.assertEqual(rows["miss"], [])
        self.assertCountEqual(rows["hidden"], [{"i": iri(i), "j": iri(f"i{j}"), "x": iri(x)}
                                               for i, x in inputs for j in range(17)] * 2)
        self.assertCountEqual(rows["product"], [dict(row, j=iri(f"i{j}")) for row in matches for j in range(17)])
        self.assertEqual(len(rows), 9)


if __name__ == "__main__":
    unittest.main()
