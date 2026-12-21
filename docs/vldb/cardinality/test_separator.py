"""Registration, refusal semantics, role checks and nonfactorizable OPTIONAL controls."""
from copy import deepcopy
import unittest

from . import fixtures as f, separator, separator_comparison as compare, separator_fixture, separator_trial
from audit_pack import parse
from prepare import digest


class Separators(unittest.TestCase):
    def test_frozen_schedule(self):
        plan = separator_trial.registration()
        self.assertEqual(plan["first_by_rank_modulo_two"], ["single", "split"])
        self.assertEqual((len(plan["focus"]), len(plan["comparison"]), len(plan["assignment"])), (165, 55, 220))
        self.assertEqual(sum(shape[0] == "parsed" for shape in plan["shapes"].values()), 218)
        self.assertEqual(len(set(plan["focus"]) & set(plan["comparison"])), 0)
        probes = list(separator_fixture.probes()) + list(separator_fixture.growth())
        tiny = parse((separator.EVIDENCE / "fixtures.json").read_bytes())
        self.assertEqual(tiny["input_sha256"], digest(b"".join(q + b"\n" for q, _, _ in probes)))
        self.assertEqual(tiny["expected_sha256"], digest(separator.canonical([[s, n] for _, s, n in probes])))
        for receipt in tiny["logs"].values():
            self.assertEqual(receipt["statuses"]["count"], 3420)
            self.assertEqual(receipt["measured"]["single"]["products"], 0)
            self.assertGreater(receipt["measured"]["split"]["products"], 0)
            for width in range(1, 8):
                row = receipt["scaling"][str(width)]
                self.assertLessEqual(row["split"]["visits"], 1 + 11 * width)
                self.assertGreaterEqual(row["single"]["visits"], 4**width)

    def test_plan_limits(self):
        tiny = parse((separator.EVIDENCE / "fixtures.json").read_bytes())
        for receipt in tiny["compiler_pressure"]["logs"].values():
            for width in (11, 30):
                row = receipt["attempts"][str(width)]
                self.assertEqual(row["single"]["status"], "plans")
                self.assertIsNone(row["single"]["size"])
                self.assertEqual(row["single"]["activity"]["calls"], 0)
                self.assertEqual(row["split"]["size"], 8**width)
                self.assertEqual(row["split"]["activity"]["plans"], 7 * width + 1)
                self.assertLessEqual(row["split"]["activity"]["visits"], 1 + 11 * width)

    def test_stress_and_low_work_are_separate(self):
        controls = {arm: dict(statuses=dict(verified=13, algebra=1), disagreements={})
                    for arm in separator.ARMS}
        self.assertTrue(compare.strict(controls))
        controls["single"]["statuses"] = dict(verified=11, timeout=2, algebra=1)
        self.assertFalse(compare.strict(controls))
        low = {arm: dict(statuses=dict(verified=11), disagreements={}) for arm in separator.ARMS}
        report = dict(disagreements={}, all_cases=dict(disagreements={}), controls=controls, lower_observed_work=low)
        self.assertFalse(compare.blocked(report))
        high_conflict = deepcopy(report)
        high_conflict["controls"]["split"]["disagreements"]["stress"] = [0, 1]
        self.assertTrue(compare.blocked(high_conflict))
        low["single"]["statuses"] = dict(verified=10, timeout=1)
        self.assertTrue(compare.blocked(report))

    def test_failed_optional_is_a_block(self):
        required = [(f.E, f.P, f.X)]
        whole = [(f.A, f.P, "?x"), ("?y", f.MISS, "?z")]
        later = [("?x", f.Q, "?w")]
        self.assertEqual(f.solve(f.GRAPH, required, [whole]), 1)
        self.assertEqual(f.solve(f.GRAPH, required, [whole[:1], whole[1:]]), 4)
        # No ?x survives the failed whole arm. The later OPTIONAL can
        # bind any subject with a q edge, including a blank subject.
        self.assertEqual(f.solve(f.GRAPH, required, [whole, later]), 6)
        self.assertEqual(f.solve(f.GRAPH, required, [whole[:1], whole[1:], later]), 6)
        # A matching overall count alone cannot verify the binding bag.
        distinct = [("?x", f.R, "?w")]
        self.assertEqual(f.solve(f.GRAPH, required, [whole, distinct]), 6)
        self.assertEqual(f.solve(f.GRAPH, required, [whole[:1], whole[1:], distinct]), 7)
        self.assertEqual(f.solve(f.GRAPH, [(f.A, f.P, "?x")], [[("?x", f.Q, "?w")]]), 6)
        self.assertEqual(f.solve(f.GRAPH, [(f.A, f.P, f.E)], []), 0)

    @staticmethod
    def record(tag, status="count", number="0", work="2 0 1 1 2 0 1 0 0"):
        return f"{tag} {status} {number} {work}\n".encode()

    def test_refusals_do_not_become_answers(self):
        first = self.record("R 0 single")
        second = self.record("R 0 split", "timeout", "-")
        end = b"E 1\n"
        checked = separator.unpack(first + second + end, ["key"])
        values, metrics = compare.diagnose(["key"], checked)
        self.assertEqual(values, {"key": 0})
        self.assertEqual(metrics["zero"], 1)
        self.assertEqual(metrics["outcomes"], {"count/timeout": 1})
        self.assertEqual(metrics["activity"]["jointly_exact"]["single"], {})
        refused = separator.unpack(self.record("R 0 single", "work", "-") + second + end, ["key"])
        self.assertEqual(compare.diagnose(["key"], refused)[0], {})
        disputed = deepcopy(checked)
        disputed["key"]["split"].update(status="count", size=5)
        conflict, detail = compare.diagnose(["key"], disputed)
        self.assertEqual(conflict, {})
        self.assertEqual(detail["disagreements"], {"key": [0, 5]})

    def test_incomplete_and_over_budget(self):
        a = self.record("R 0 single")
        b = self.record("R 0 split")
        end = b"E 1\n"
        malformed = [b + a + end, a + b + end[:-1], a + b, a + end, a + a + end,
                     a + self.record("R 0 split", "timeout", "0") + end,
                     a + self.record("R 0 split", number="-") + end,
                     a + self.record("R 0 split", work="1 0 1 1 1 1 1 1 1") + end,
                     a + self.record("R 0 split", work="1 0 20000001 1 1 0 1 0 0") + end,
                     a + self.record("R 0 split", work="1 0 1 1 200000001 0 1 0 0") + end,
                     self.record("R 0 single", work="2 1 1 1 1 0 1 0 1") + b + end]
        for raw in malformed:
            with self.assertRaises(ValueError):
                separator.unpack(raw, ["key"])
