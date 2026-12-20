"""Independent checks of oriented closures, duplicate routes and hidden witnesses."""
import unittest

if __package__:
    from . import path_frontiers as paths
else:
    import path_frontiers as paths


class Frontiers(unittest.TestCase):
    def test_alternating_cycle_passes_and_dead_components(self):
        graph = paths.union_graph(17, 3)
        rows = {k: a["results"]["bindings"] for k, _, a in paths.union_cases(graph)}
        expected = [{"i": paths.iri(f"i{i}"), "x": paths.iri(f"x{i}_{j}")} for i in [0, 16] for j in [0, 1]]
        for name in ("connected", "duplicate", "sequential", "reverse", "mixed", "sparse", "single"):
            self.assertCountEqual(rows[name], expected, name)
        self.assertEqual(rows["miss"], [])
        self.assertCountEqual(rows["outer"], expected * 2)
        self.assertCountEqual(rows["hidden"], [
            {"i": paths.iri(f"i{i}"), "j": paths.iri(f"i{j}")}
            for i in range(17) for j in [0, 16]
        ] * 2)
        self.assertCountEqual(rows["product"], [
            {"i": paths.iri(f"i{i}"), "j": pair["i"], "x": pair["x"]}
            for i in range(17) for pair in expected
        ])

    def test_dense_exit_gaps_and_duplicate_arms(self):
        graph = paths.frontier_graph(9, 4)
        rows = {k: [row["x"]["value"] for row in a["results"]["bindings"]]
                for k, _, a in paths.frontier_cases(graph)}
        def iri(name):
            return paths.iri(name)["value"]

        sinks = [iri(f"t{i:04}") for i in range(2048)]
        plus = sinks + [iri("escape"), iri("hub")]
        self.assertCountEqual(rows["sinks"], plus)
        self.assertCountEqual(rows["sinks2"], plus)
        self.assertCountEqual(rows["control"], plus * 2)
        self.assertCountEqual(rows["forward"], sinks)
        for k in ("optional", "backward"):
            self.assertCountEqual(rows[k], sinks + [iri("hub")], k)
        dense = [iri(f"d{i:02}") for i in range(4)]
        self.assertCountEqual(rows["dense"], dense + [iri("z")])
        self.assertCountEqual(rows["dense_rev"], dense)
        self.assertEqual(rows["outside"], [iri("outside")])
        self.assertEqual(rows["noreach"], [])
        self.assertEqual(len(rows["ring"]), 9)
        self.assertEqual(len(rows["chain"]), 9)

    def test_search_needs_each_orientation(self):
        graph = {("x", "p", "y"), ("z", "q", "y"), ("z", "p", "x")}
        self.assertEqual(paths.search(graph, "x", ["p", "^q"], "+"), {"x", "y", "z"})
        self.assertEqual(paths.search(graph, "x", ["p", "q"], "+"), {"y"})
        self.assertEqual(paths.search(graph, "x", ["p", "^q"], "?"), {"x", "y"})


if __name__ == "__main__":
    unittest.main()
