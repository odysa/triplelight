"""Independent checks of the diagonal graph generator and expected typed bags."""
import unittest

if __package__:
    from . import path_diagonal as diagonal
else:
    import path_diagonal as diagonal


class Diagonal(unittest.TestCase):
    def test_domain_and_partial_cycles(self):
        graph = diagonal.graph(27, 4)
        rows = {k: v["results"]["bindings"] for k, _, v in diagonal.cases(graph)}
        mixed = {0, 13, 26, *range(4, 10), *range(17, 23)}
        domain = {v for s, _, o in graph for v in (s, o)}
        self.assertEqual(len(domain), 58)
        for key, expected in {
            "ring": range(27), "ring_inverse": range(27), "chain": [], "dense": range(4),
            "mixed": mixed, "mixed_inverse": mixed, "loops": range(27), "sinks": [], "absent": [],
        }.items():
            self.assertCountEqual(rows[key], [{"x": diagonal.iri(f"v{i}")} for i in expected], key)
        for key in ("star", "unknown", "nullable"):
            self.assertCountEqual(rows[key], [{"x": diagonal.iri(x)} for x in domain], key)
        self.assertEqual(len(rows), 12)

    def test_self_loop_multiple_cycles_and_outgoing_tail(self):
        edges = {("a", "p", "a"), ("a", "p", "b"), ("b", "p", "a"),
                 ("b", "p", "c"), ("c", "p", "d"), ("d", "p", "c"),
                 ("d", "p", "e"), ("e", "p", "f"), ("f", "q", "e")}
        self.assertCountEqual(diagonal.cycles(edges, "p"), ["a", "b", "c", "d"])
        self.assertFalse(list(diagonal.cycles(edges, "q")))


if __name__ == "__main__":
    unittest.main()
