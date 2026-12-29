"""Adversarial checks on the archived projection. No engine sessions."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify
import packet as p
from metrics import Tables, pair, verify_capacity


class ClockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = p.receipt("01", "small")
        cls.model = cls.packet["profile"]
        _, cls.cases = p.protocol.prepare()
        cls.jobs = p.reference.schedule(cls.model, cls.cases)
        cls.recorded = p.anchors(p.DATA, "01")[2]["profiles"][0]
        cls.clocks = p.observations()["small"]

    def audit(self, measure):
        return verify.reconstruct(self.packet, self.model, self.cases, self.jobs, self.recorded, measure)

    def test_original(self):
        report, _ = self.audit(self.clocks)
        self.assertEqual(report["coverage"]["correct"], 3492)
        self.assertEqual(len(report["timing"]["ids_first"]["worst_native"]), 15)

    def test_timing_omissions(self):
        for action in ("drop", "prepend", "empty"):
            m = deepcopy(self.clocks)
            if action == "drop":
                m["workers"][12][1].pop()
            elif action == "prepend":
                m["workers"][0][1].append([1, 2])
            else:
                m["workers"][12][0] = 0
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.audit(m)

    def test_duration(self):
        for value in (0, -1, True, 10**16):
            m = deepcopy(self.clocks)
            m["workers"][12][1][0][0] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "duration"):
                self.audit(m)
        m = deepcopy(self.clocks)
        m["workers"][12][1][0][0] -= 1
        with self.assertRaisesRegex(ValueError, "report digest"):
            self.audit(m)

    def test_index(self):
        with self.assertRaises(ValueError):
            p.reference.registration_index(p.DATA / "matrix01/registration.json", p.INDEX["02"])
        with self.assertRaises(ValueError):
            p.reference.registration_index(p.DATA / "matrix01/registration.json", p.INDEX["01"], True)

    def test_incomplete_command(self):
        # Preserve the actual argument dependency that blocked the first archive replay.
        with self.assertRaisesRegex(ValueError, "bound kit requires registration"):
            next(p.reference.panels(bound_kit=p.DATA / "producer"))


class Challenges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = p.receipt("02", "adversary")
        cls.panel = next(p.reference.panels(adversary=True))

    def grade(self, packet):
        return p.captures.evaluate(packet, self.panel, self.packet["plan"])

    def locate(self, packet, arm, case):
        job = next(j for j in self.panel[6] if (j["api"], j["arm"]) == ("http", arm))
        return next(r for r in packet["rows"] if r[0] == job["name"] and r[2] == case)

    def test_incomplete_and_unanswered(self):
        result = self.grade(self.packet)
        self.assertTrue(result["admission"])
        self.assertFalse(result["all_correct"])
        self.assertEqual(result["stack_full"], {"declined_api_refusal": 2})
        broken = deepcopy(self.packet)
        broken["rows"].pop()
        with self.assertRaisesRegex(ValueError, "call order"):
            self.grade(broken)

    def test_refusal_body(self):
        broken = deepcopy(self.packet)
        self.locate(broken, "K", "cap65536")[10] = None
        with self.assertRaises(ValueError):
            self.grade(broken)
        with self.assertRaises(ValueError):
            p.captures.http_failure("memory_limit", 503, b"query timed out")

    def test_stack_reservations(self):
        for name, key, value in (
            ("cap65536", "stack_full", 0),
            ("cap65536", "output_bytes", 32),
            ("cap65535", "active_peak", 65536),
            ("wide40960", "depth_peak", 64),
            ("wide64", "stack_bytes", 14 * 64),
            ("star64", "bucket_peak", 63),
            ("star64", "active_peak", 2),
        ):
            broken = deepcopy(self.packet)
            self.locate(broken, "K", name)[9][key] = value
            with self.subTest(case=name, field=key):
                self.assertFalse(self.grade(broken)["admission"])

    def test_partial_domain(self):
        broken = deepcopy(self.packet)
        marker = self.locate(broken, "I", "wide64")[9]
        self.assertEqual((marker["domain_complete"], marker["candidates"]), (0, 87379))
        marker["domain_complete"] = 1
        self.assertFalse(self.grade(broken)["admission"])

    def test_interval(self):
        entry = next(s for s in self.grade(self.packet)["sparse"] if s["case"] == "wide64")
        event = self.locate(self.packet, "K", "wide64")[9]
        verify_capacity(1 << 20, event, entry)
        self.assertEqual(entry["external_bytes_interval"], [343, 356])
        for bounds in ([342, 356], [343, 355], [344, 356]):
            with self.assertRaisesRegex(ValueError, "interval"):
                verify_capacity(1 << 20, event, dict(entry, external_bytes_interval=bounds))

    def test_no_pair_after_decline(self):
        bad = {"verdict": "memory_limit", "event": {"status": "declined"}}
        with self.assertRaisesRegex(ValueError, "unverified pair"):
            pair(Tables(), "adversary", "challenge", {"T": bad, "K": bad}, {"baseline": "T", "arm": "K"})


if __name__ == "__main__":
    unittest.main()
