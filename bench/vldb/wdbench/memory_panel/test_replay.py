"""No graph, Linux service, network access or private input required."""
from copy import deepcopy
import gzip
import unittest
from unittest.mock import patch

from audit_pack import encoded, parse
import run
from . import protocol as spec
from . import replay as panel
from .__main__ import check


OUT = spec.RESULTS / "wd-linux-memory-01"
PIN = "e821a2fd44047cbb1c2bccb658946ec0e8abd83dcbb69afbbd4b546372ce919a"


class MemoryPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (OUT / "panel.json.gz").read_bytes()
        cls.data = parse(gzip.decompress(cls.raw))
        # Replay all 1,249 V3 bags once. Reuse them for the small mutation tests.
        oracle = panel.gap_provenance.reference_data(run.ISOLATED_BNODES, spec.REFERENCE)
        cls.bags = oracle[0]
        cache = patch.object(panel.gap_provenance, "reference_data", return_value=oracle)
        cache.start()
        cls.addClassCleanup(cache.stop)

    def test_independent_answers_and_denominators(self):
        self.assertEqual(len(self.bags), 1249)
        summary = check(self.raw, PIN)
        self.assertEqual(encoded(summary), (OUT / "summary.json").read_bytes())
        self.assertEqual(summary["fallback_caps_mib"], [2048, 4096])
        self.assertEqual(summary["active_slots"], 20)
        self.assertEqual(summary["cold_slots"], 20)
        self.assertEqual(summary["assigned"], 236)
        self.assertEqual(summary["outcomes"], dict(verified_match=104, memory_limit=117, worker_oom=15))
        self.assertTrue(all(not s.get("issues") for s in summary["slots"]))
        self.assertEqual(len(summary["fixed_tail"]["cases"]), 5)
        for cap in spec.CAPS:
            self.assertNotIn("ids_ns", summary["pairs"][f"main-{cap}"])
        self.assertEqual(summary["pairs"]["tail-4096"]["changed_cases"]["verified_match -> worker_oom"],
                         ["c2rpqs/427"])
        with self.assertRaises(ValueError):
            check(self.raw, "a" * 64)

    def test_changed_membership_or_controls(self):
        for issue in ("remove", "order", "fallback", "timeline", "cache", "worker", "digest", "unrecognized"):
            data = deepcopy(self.data)
            slots = data["slots"]
            if issue == "remove":
                slots.pop()
            elif issue == "order":
                slots[0], slots[1] = slots[1], slots[0]
            elif issue == "fallback":
                slots[8].pop("skipped")
            elif issue == "timeline":
                slots[1]["windows_ns"] = slots[0]["windows_ns"]
            elif issue == "cache":
                slots[12]["cache_mib"] = 6144
            elif issue == "worker":
                slots[4]["workers"][0]["controls"]["memory.max"] *= 2
            elif issue == "digest":
                data["source_hashes"][0] = "0" * 64
            else:
                slots[0]["unknown"] = "extra"
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                panel.replay(data)

    def test_overstated_completion_and_oom(self):
        for issue in ("typed", "reference", "rows", "clock", "relabel", "kill"):
            data = deepcopy(self.data)
            good = next(r for r in data["slots"][1]["samples"] if r["status"] == "ok")
            bad = next(r for r in data["slots"][4]["samples"] if r["status"] == "worker_oom")
            if issue == "typed":
                good["typed"][1] = "9" * 64
            elif issue == "reference":
                good["reference"] = "match"
            elif issue == "rows":
                good["id_rows"] += 1
            elif issue == "clock":
                good["ids_ns"] = good["wall_ns"] + 1
            elif issue == "relabel":
                bad["status"] = "memory_limit"
            else:
                data["slots"][4]["workers"][0]["final"]["oom_kill"] = 0
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                panel.replay(data)

    def test_cold_needs_every_file_and_local_kill_needs_both_counters(self):
        data = deepcopy(self.data)
        data["slots"][0]["resident_pages"]["before"]["pos"] = 1
        summary = panel.replay(data)
        self.assertEqual(summary["cold_slots"], 19)
        self.assertIn("residual_pages", summary["slots"][0]["issues"])
        for oom, killed in ((0, 1), (1, 0), (0, 0)):
            self.assertFalse(spec.qualifies(dict(reason="worker_oom", final=dict(oom=oom, oom_kill=killed))))
        self.assertTrue(spec.qualifies(dict(reason="startup_oom", final=dict(oom=1, oom_kill=2))))
