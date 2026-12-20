"""Run with python3 -m unittest discover -s bench/vldb/admission."""
from pathlib import Path
import tempfile
import unittest

from cases import XSD, binding, generate, oracle, workload
from run import canonical, compare, trace


class AdmissionTest(unittest.TestCase):
    def test_set_input_bag_join(self):
        # Repeated physical triples collapse, two distinct keys each see all three values.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.nt"
            edges = [("k", 0), ("k", 0), ("k", 1), ("v", -1), ("v", 0), ("v", 3), ("v", 3)]
            path.write_text("".join(f'<urn:s:0> <urn:mixed:{p}> "{v}"^^<{XSD}integer> .\n'
                                    for p, v in edges))
            groups, _ = oracle(path)
        self.assertEqual(groups["mixed"], {0: [3, 2], 1: [3, 2]})
        row = binding(0, 3, 2)
        self.assertEqual(row["avg"], dict(type="literal", datatype=XSD + "decimal",
                                          value="0.6666666666666666666666666667"))

    def test_density_and_parameter_variation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.nt"
            generate(path, 10000)
            groups, d = oracle(path)
        self.assertLess(d["density79"]["v"]["density"], .80)
        self.assertGreater(d["density81"]["v"]["density"], .80)
        self.assertEqual(d["extra"]["v"]["multi"], 1)
        self.assertEqual(d["far"]["v"]["rows"], 5001)
        self.assertEqual(d["far"]["v"]["last"], 9999)
        requests = list(workload(groups, 32, canonical))
        self.assertEqual(len({q["query"] for q in requests}), len(requests))
        self.assertTrue(all(q["expected"][0] == 63 for q in requests))

    def test_pressure_schedule_and_distinct_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.nt"
            generate(path, 10000, pressure=True)
            groups, _ = oracle(path)
        requests = list(workload(groups, 3, canonical, pressure=True))
        self.assertEqual(len(requests), 30)
        self.assertEqual(len({q["expected"][1] for q in requests}), 30)
        burst = [q["step"] for q in requests if q["phase"].startswith("burst")]
        self.assertEqual(burst, [1, 1, 2] * 4)
        self.assertEqual(requests[-1]["phase"], "revisit_hot2")
        shifted = list(workload(groups, 8, canonical, shift=True))
        self.assertEqual(len(shifted), 48)
        self.assertEqual(len({q["expected"][1] for q in shifted}), 48)
        self.assertEqual(shifted[16]["phase"], "shift_hot2")
        self.assertEqual(shifted[-1]["phase"], "shift_burst0")

    def test_crossover_must_survive_reversals(self):
        a = [dict(ms=3)] * 4
        b = [dict(ms=v) for v in (2, 5, 1, 1)]
        self.assertEqual(compare(a, b), dict(cumulative_saved_ms=[1, -1, 1, 3], break_even=3))
        self.assertIsNone(compare(a, a)["break_even"])
        self.assertIsNone(compare(b, a)["break_even"])

    def test_diagnostics_stay_with_their_request(self):
        with tempfile.TemporaryFile() as log:
            log.write(b"plan_trace strategy=earlier\n")
            pos = log.tell()
            log.write(b"column_cache status=ready predicate=7 bytes=99 reason=ok\n"
                      b"plan_trace strategy=column-integer-group patterns=2\n")
            log.flush()
            self.assertEqual(trace(log, pos), dict(strategies=["column-integer-group"], cache=[
                dict(status="ready", predicate=7, bytes=99, reason="ok")]))
