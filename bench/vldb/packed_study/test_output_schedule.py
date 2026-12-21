"""Independent cut enumeration and counterexamples for bounded output buffering."""
from itertools import permutations, product
import unittest

from output_schedule import Trace, brute


class Output(unittest.TestCase):
    def test_independent_enumeration(self):
        cases = 0
        for n in (3, 4, 5, 6):
            for arrivals in permutations(range(n)):
                for byte_sizes in product((1, 2), repeat=n):
                    trace = Trace(arrivals, byte_sizes)
                    for k in (1, 2):
                        result = trace.compare(k, 3)
                        optimum = brute(trace, k, 3)
                        self.assertEqual(result["fixed"], brute(trace, k, 3, True))
                        self.assertLessEqual(result["lower"], optimum)
                        self.assertGreaterEqual(result["upper"], optimum)
                        if k == 1:
                            self.assertEqual(result["dynamic"], optimum)
                        cases += 1
        self.assertEqual(cases, 100704)

    def test_frozen_cuts_can_lose(self):
        trace = Trace((0, 2, 1, 3, 4), (1, 1, 1, 1, 2))
        s = trace.compare(1, 3)
        self.assertEqual((s["dynamic"], s["fixed"], s["recent"]), (3, 4, 4))

    def test_two_slots_need_not_be_exact(self):
        trace = Trace((1, 6, 0, 4, 5, 2, 3), (1,) * 7)
        s = trace.compare(2, 2)
        self.assertEqual(brute(trace, 2, 2), 4)
        self.assertEqual((s["dynamic"], s["fixed"], s["recent"]), (5, 5, 4))

    def test_one_slot_exact_with_uneven_lengths(self):
        # Compare against every admissible subset of ties between frames.
        for order in permutations(range(5)):
            for sizes in product((1, 3, 4), repeat=5):
                trace = Trace(order, sizes)
                self.assertEqual(trace.place(1, 6, "deadline")[0], brute(trace, 1, 6))
