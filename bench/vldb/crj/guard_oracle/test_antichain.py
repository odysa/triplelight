"""The weaker frame must be observed, at the same graph, and proved before any omission."""
from itertools import product
import math
from pathlib import Path
import unittest

from . import antichain as a
from . import cases
from .offline import distance


class Antichain(unittest.TestCase):
    def test_all_projected_binding_pairs_and_later_weak_seed(self):
        graphs = {0: cases.graph([[1, 3], [2, 4]])}
        atoms = cases.patterns(2)
        choices = [dict(x=x, u=u) for x, u in product((None, 1, 2), (None, 9, 11))]
        for first, second in product(choices, repeat=2):
            rows = [first, second, dict(second, ignored=77)]
            truth = cases.Truth(cases.Case("pairs", 2, atoms, graphs, "default", rows, True))
            reps = a.minima(truth, [0, 1, 2])
            self.assertNotIn(2, reps)
            self.assertTrue(all(any(a.covers(truth, i, j) for i in reps) for j in range(3)))
            self.assertEqual(sum(distance(atoms, truth.frames[i]) for i in reps), a.exhaustive(truth, [0, 1, 2]))
            self.assertEqual(truth.combine([True]*3), truth.expected)
        truth = cases.Truth(cases.Case("later", 2, atoms, graphs, "default",
                                      [dict(x=1), dict(u=9), dict(x=None), {}], True))
        self.assertEqual(a.minima(truth, range(4)), [2])

    def test_graph_and_binding_scope(self):
        graphs = {7: cases.graph([[1], [2]]), 8: cases.graph([[1], [1]])}
        case = cases.Case("graphs", 2, cases.patterns(2), graphs, "graph_var", [{}, dict(x=1)], False)
        truth = cases.Truth(case)
        self.assertEqual(a.minima(truth, range(4)), [0, 1])
        self.assertTrue(a.covers(truth, 0, 2))
        self.assertFalse(a.covers(truth, 2, 0))
        self.assertFalse(a.covers(truth, 0, 3))
        self.assertTrue(math.isinf(a.exhaustive(truth, range(4))))
        self.assertTrue(truth.rows[3])
        with self.assertRaisesRegex(ValueError, "finite oracle"):
            a.exhaustive(truth, range(11))

    def test_exact_probe_order_with_unknown_tail_is_not_a_minimal_transcript(self):
        case = next(c for c in a.stress() if c.key == "tail-2-64-1-1")
        truth = cases.Truth(case)
        self.assertEqual(a.minima(truth, [0, 1]), [1])
        # In the first frame the subject is bound. A wildcard proof cannot start with its SPO prefix.
        raw = b"0 0 3 1 65 100 0 51 3 200 0 0 9 2 101 65 0 51\n"
        with self.assertRaisesRegex(ValueError, "wrong physical prefix"):
            a.verify([truth], "test", raw, raw)

    def test_release_preserves_gains_and_worst_live_case(self):
        folder = Path(__file__).resolve().parents[3] / "results/crj-guard-minimal"
        replay = a.evaluate(folder, "read")
        first, stress = replay["original"], replay["tail"]
        self.assertEqual(first["total"]["exact_calls"], 5351)
        self.assertEqual(first["total"]["minimal_calls"], 4738)
        self.assertEqual(first["total"]["minimal"], 610)
        self.assertEqual(first["total"]["minimal_skipped"], 1042)
        self.assertEqual(len(first["missed"]), 2)
        self.assertTrue(all(r["optimum"] is None for r in first["missed"]))
        self.assertGreater(stress["total"]["higher"], 0)
        witness = next(row for row in stress["changed"] if row["query"] == "tail-2-64-1-1")
        self.assertEqual((witness["exact_calls"], witness["minimal_calls"]), (3, 32))
        self.assertFalse(witness["empty"] or witness["exact"] or witness["minimal"])


if __name__ == "__main__":
    unittest.main()
