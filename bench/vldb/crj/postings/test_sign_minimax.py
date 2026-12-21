from collections import Counter
from itertools import permutations, product
import unittest

from .sign_minimax import costs, fixed_guard
from .sign_prefix import predict


class ProbeOrders(unittest.TestCase):
    def test_every_independent_sign_assignment_preserves_the_same_endpoint_degrees(self):
        # Each pair has its own two sources and two targets. Targets have
        # no outgoing edges. Thus one-step adjacency is positive closure.
        for signs in product((False, True), repeat=4):
            edges = set()
            for i, yes in enumerate(signs):
                a, b = 4*i, 4*i+1
                c, d = 4*i+2, 4*i+3
                edges.update(((a, c), (b, d)) if yes else ((a, d), (b, c)))
            sources, targets = zip(*edges)
            self.assertEqual(Counter(sources), Counter(j for j in range(16) if j % 4 < 2))
            self.assertEqual(Counter(targets), Counter(j for j in range(16) if j % 4 >= 2))
            self.assertEqual(tuple((4*i, 4*i+2) in edges for i in range(4)), signs)

    def test_every_permutation_and_assignment_in_the_strict_guard_gap(self):
        weights = (4, 3, 2, 2, 2, 2, 2)
        signs = list(product((1, -1), repeat=7))
        orders = set(permutations(weights))
        self.assertEqual(len(orders), 42)
        static = [max(predict(tuple(a*b for a, b in zip(order, assignment, strict=True)), "guard").labels
                      for assignment in signs) for order in orders]
        self.assertEqual(min(static), 6)
        self.assertEqual(fixed_guard(sum(weights), weights), 6)
        self.assertEqual(costs("guard", weights), (5, 6))

        adaptive = []
        for assignment in signs:
            signed = [a*b for a, b in zip(weights, assignment, strict=True)]
            # Reveal 3,2,2. At a 4:3 split reveal the four. At a 5:2
            # split reveal another two, then the four if still undecided.
            tail = [0, 4] if abs(sum(signed[1:4])) == 1 else [4, 0]
            order = [1, 2, 3, *tail, 5, 6]
            adaptive.append(predict(tuple(signed[i] for i in order), "guard").labels)
        self.assertEqual(max(adaptive), 5)
