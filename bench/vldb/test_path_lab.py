"""Cross-check the synthetic path lab by forward traversal on the reduced graph."""
from collections import Counter
import unittest

if __package__:
    from . import path_lab as lab
    from .path_frontiers import search
    from .path_membership import iri
else:
    import path_lab as lab
    from path_frontiers import search
    from path_membership import iri


class PathLab(unittest.TestCase):
    def test_reduced_bags(self):
        size = 7
        edges = lab.graph(size)
        domain = {v for x, _, y in edges for v in (x, y)}
        sources = {x for x, p, _ in edges if p == "ring"}
        cases = [*lab.selective(edges), *lab.broad(edges)]
        expected = {name: data["results"]["bindings"] for name, _, data in cases}
        self.assertEqual(len(expected), len(cases))
        self.assertEqual({name for name, _, _ in lab.broad(edges)}, lab.GUARDS)
        pair = [{"x": iri(x), "y": iri(y)}
                for x in sources for y in search(edges, x, ["ring"], "+")]
        self.assertEqual(len(pair), size ** 2 + 9)
        for name in ("simple_pairs", "choice_pairs", "sequence_pairs"):
            self.assertCountEqual(expected[name], pair, name)
        self.assertCountEqual(expected["cycle"], [{"x": iri(x)} for x in sources])
        self.assertCountEqual(expected["domain"], [{"x": iri(x), "y": iri(x)} for x in domain])
        self.assertEqual(len(expected["source_full"]), size ** 2 + 9)

        accepted = [(s, t) for s in domain for t in search(edges, s, ["ring"], "*")
                    if (t, "exit", "goal") in edges]
        self.assertEqual(len(accepted), 6)
        for step in ("simple", "choice", "sequence"):
            for op in ("star", "plus"):
                self.assertCountEqual(expected[step + "_" + op],
                                      [{"s": iri(s), "t": iri(t)} for s, t in accepted])
        self.assertCountEqual(expected["alternating_closures"],
                              [{"s": iri(s), "t": iri(t)} for s, t in accepted] * 2)
        self.assertCountEqual(expected["alternatives_exit"],
                              [{"s": iri("b"), "t": iri("c")}, {"s": iri("c"), "t": iri("a")}] * 2)
        self.assertEqual(len(expected["alternatives"]), 2 * (size * size + size + 3))
        self.assertEqual(len(expected["nested"]), 18)
        self.assertEqual(Counter(row["s"]["value"] for row in expected["hidden"]),
                         Counter({iri(x)["value"]: 6 for x in ("a", "b", "c")}))
        self.assertEqual(expected["source"], expected["source_join"])
        self.assertEqual(len(expected["source_product"]), 6 * (size + 3))
        self.assertCountEqual(expected["simple_product"], expected["choice_product"])
        self.assertEqual(len(expected["simple_product"]), 3 * (size + 3))


if __name__ == "__main__":
    unittest.main()
