"""Independent cut enumeration and counterexamples for bounded output buffering."""
import gzip
from hashlib import sha256
from itertools import permutations, product
import unittest

from check_output import RESULTS, check
from output_schedule import Trace, brute


class Output(unittest.TestCase):
    def test_bounded_output_receipt(self):
        raw = RESULTS / "vldb-pos-buffers-v1/events.jsonl.gz"
        self.assertEqual(sha256(gzip.decompress(raw.read_bytes())).hexdigest(),
                         "32e5266e6fd4ad44016cb5f021b74bbc63c288dc01e1637109a0c80bdd6c492e")
        report = check(raw)
        self.assertEqual(report["summary"], dict(original_runs=33916, automatic_runs=1035,
                         no_improvement=2, vetoed_cases=3, outputs=168, vetoes=24))
        for mode, total in (("recent", 1164), ("fixed", 1039), ("dynamic", 1035), ("lower", 786)):
            self.assertEqual(sum(min(v[mode] for v in cell["schedules"].values())
                                 for cell in report["cases"].values() if cell["admitted"]), total)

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
