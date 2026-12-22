"""Cross-check the vector directory, growth examples and complete compact replay."""

from itertools import permutations, product
import json
from unittest import TestCase

from . import role_dense as model


class Dense(TestCase):
    def test_complete_ledger(self):
        expected = model.trace.PACKET.with_name("dense-results.json")
        measured = model.audit(model.trace.read())
        self.assertEqual(measured, json.loads(expected.read_bytes()))
        self.assertEqual(measured["panels"]["clip"]["n"], 1248)
        self.assertEqual(measured["extras"]["clip"]["n"], 944)

    def test_directory(self):
        # Four owners go live. Each may retire immediately or become
        # permanent first. Cross every activation order with every exit order.
        for opened, removed in product(permutations(range(4)), repeat=2):
            for flags in range(16):
                pool = model.Dense((4, 0), "clip")
                events = [(0, x) for x in opened]
                events += [(1, x) for x in removed if flags & (1 << x)]
                events += [(2, x) for x in removed]
                present = {}
                for action, key in events:
                    pool.step(action, 0, key)
                    if action == 2:
                        del present[key]
                    else:
                        present[key] = 2*action
                    for i in (0, 2):
                        self.assertEqual(set(pool.members[i]), {k for k in present if present[k] == i})
                        for k in range(4):
                            if present.get(k) != i:
                                self.assertEqual(pool.position[i][k], 128)
                            else:
                                self.assertEqual(pool.members[i][pool.position[i][k]], k)

    def test_prefix_risk(self):
        for width, stop, expected in ((128, 65, 29064), (128, 128, 57288)):
            requests = [(0, 0, 0)] + [(0, 1, j) for j in range(stop)]
            cuts = [(*t, 0, 0, 0) for t in requests]
            workload, _ = model.simulate((1, width), cuts, "clip")
            self.assertEqual(workload["transient"], 71024)
            self.assertEqual(workload["boxed_growth"], expected)
            self.assertEqual(workload["copied"], 127*368)
            self.assertEqual(workload["swaps"], 0)

    def test_late_promotion(self):
        # The second owner leaves while the first is still waiting for its
        # promoted representative. The directory must not alias the key.
        pool = model.Dense((128, 7), "clip")
        for change in ((0, 0, 127), (0, 0, 3), (1, 0, 127), (2, 0, 3)):
            pool.step(*change)
        self.assertEqual(pool.position[2][127], 0)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pool.step(0, 0, 127)
        pool.step(2, 0, 127)
        self.assertEqual(pool.position[2][127], 128)
