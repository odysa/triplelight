import unittest
from collections import defaultdict

from products import FAMILIES, P, fixture


class Products(unittest.TestCase):
    def test_independent_join_and_closure_agree_on_even_odd_and_singleton(self):
        for family in FAMILIES:
            for size in [1, 2, 3, 5, 16]:
                edges, text, case = fixture(family, size)
                # Read both unary relations and check every cell by a
                # one-sided closure without using the generator formula.
                starts = [a for a, p, _ in edges if p.endswith(":left")]
                ends = {a for a, p, _ in edges if p.endswith(":right")}
                adjacency = defaultdict(list)
                for a, p, b in edges:
                    if p == P:
                        if b"^" in text:
                            a, b = b, a
                        adjacency[a].append(b)
                matches = 0
                for start in starts:
                    seen = set()
                    todo = [start]
                    while todo:
                        for v in adjacency[todo.pop()]:
                            if v not in seen:
                                seen.add(v)
                                todo.append(v)
                    matches += len(seen & ends)
                self.assertEqual(case["expected_count"], matches)
                self.assertEqual(case["rows"], len(starts) * len(ends))
                self.assertLessEqual(len(edges), 6 * size)


if __name__ == "__main__":
    unittest.main()
