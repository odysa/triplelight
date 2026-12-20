import unittest
from closed_walks import answers, edges


class ClosedWalks(unittest.TestCase):
    def test_counts_include_fixed_link_witnesses(self):
        n = 8
        for shape, rows in {"cycle": n, "spokes": n*n+n, "funnel": 0, "chain": 0,
                            "bridges": n, "cross": n}.items():
            with self.subTest(shape=shape):
                self.assertEqual(sum(answers(edges(shape,n)).values()), rows)

    def test_hidden_assignments(self):
        self.assertEqual(answers({(0,1),(0,2),(1,0),(2,0)}), {0:2,1:2,2:2})
