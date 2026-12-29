"""Offline checks on the published study and altered copies held in memory."""
from collections import Counter
from itertools import permutations
from math import isclose
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import verify


class Replay(unittest.TestCase):
    def setUp(self):
        self.data = checks.read()

    def test_balance(self):
        order = list(checks.schedule())
        for case in checks.ROWS:
            for api in checks.API:
                arms = ["".join(j["arm"] for j in order if (j["case"], j["api"], j["block"]) == (case, api, b))
                        for b in range(1, 5)]
                self.assertTrue(all(len(set(position)) == 4 for position in zip(*arms, strict=True)))
                self.assertEqual(Counter(x+y for s in arms for x, y in zip(s, s[1:])),
                                 Counter(x+y for x, y in permutations(checks.ARMS, 2)))

    def test_published_order(self):
        doc = (checks.HERE/"README.md").read_text()
        for block in range(1, 5):
            jobs = [r for r in checks.schedule() if r["block"] == block]
            aliases = "".join(r["case"] for r in jobs[::8])
            first = checks.API[jobs[0]["api"]]
            groups = ["".join(j["arm"] for j in jobs[:8] if j["api"] == api) for api in checks.API]
            self.assertIn(f"| {block} | {aliases} | {first} | {groups[0]} | {groups[1]} |", doc)

    def test_census(self):
        summary = verify.summarize(self.data)
        self.assertEqual([r["expected_audit_exit"] for r in summary["phases"].values()], [0, 3, 3])
        self.assertEqual(len(summary["timed_process_peaks"]), 128)
        for c in summary["cells"]:
            for p, r in c["pairs"].items():
                self.assertEqual(sum(r[k] for k in ("both", "numerator_only", "denominator_only", "neither")), 4)
                if c["case"] == "T":
                    self.assertNotIn("control_clocks", c)
                    self.assertNotIn("native_ns", r)
                    self.assertNotIn("wall_ns", r)
                    self.assertEqual(c["pairs"]["P/S"]["numerator_only"], 4)
                else:
                    self.assertEqual(r["both"], 4)
                    for key in verify.CLOCKS:
                        x = r[key]["numerator"]
                        observed = c["control_clocks"][p[0]][key]
                        self.assertEqual(observed["p50"], sorted(x)[1])
                        self.assertEqual(observed["service_qps"], 4e9/sum(x))
        for s in summary["savings"].values():
            self.assertEqual(s, {"bytes": 1436928, "added_edge_seeks": 413})

    def test_block_ratio_and_failures(self):
        def rows(times):
            return [dict(status="match", native_ns=t, wall_ns=t+10) for t in times]
        x, y = rows([5, 180, 5, 180]), rows([10, 100, 10, 100])
        z = verify.contrast("A", x, y)
        self.assertTrue(isclose(z["native_ns"]["geometric_ratio"], 0.9**0.5))
        self.assertEqual(z["native_ns"]["slower"], 2)
        self.assertNotIn("native_ns", verify.contrast("T", x, y))
        x[0]["status"] = "memory_limit"
        z = verify.contrast("A", x, y)
        self.assertEqual(z["denominator_only"], 1)
        self.assertNotIn("native_ns", z)

    def test_mutations(self):
        for name, i, change in (
            ("calls", 0, {"block": 1}), ("calls", 0, {"case": "A"}),
            ("calls", 0, {"rows": 234}), ("calls", 2, {"rows": 0}),
            ("calls", 2, {"http_failure": None}), ("calls", 34, {"sample": "repeat"}),
            ("calls", 36, {"native_ns": 0}), ("calls", 280, {"wall_ns": 1}),
            ("workers", 0, {"ready_ns": 300_000_000_001}), ("workers", 2, {"unit": 4}),
            ("workers", 0, {"peak_rss_kib": 0}), ("traces", 1, {"unit": 1}),
            ("traces", 0, {"mode": "packed"}), ("traces", 0, {"scc_bytes": 0}),
            ("traces", 0, {"fill_seeks": 0}), ("traces", 4, {"rows": 236}),
        ):
            with self.subTest(name=name, change=change):
                saved = self.data[name][i]
                self.data[name][i] = dict(saved, **change)
                with self.assertRaises(ValueError):
                    checks.validate(self.data)
                self.data[name][i] = saved
        self.data["calls"].pop()
        with self.assertRaises(ValueError):
            checks.validate(self.data)

    def test_concordance_after_clock_change(self):
        # Plausible positive clocks can retain phase counts while changing an eligible pair.
        row = next(r for r in self.data["calls"] if r["phase"] == "timed" and r["case"] == "A")
        row["native_ns"] -= 1
        checks.validate(self.data)
        with self.assertRaisesRegex(ValueError, "registered numeric"):
            checks.registered(self.data["calls"])

    def test_phase_pin(self):
        self.data["reports"]["timed"]["outcomes"]["match"] += 1
        with self.assertRaises(ValueError):
            checks.validate(self.data)

    def test_files(self):
        verify.replay()
        root = ElementTree.parse(checks.HERE/"completion.svg").getroot()
        self.assertEqual(root.get("role"), "img")
        self.assertTrue(root.findtext("{*}title") and root.findtext("{*}desc"))
        self.assertFalse(root.findall(".//{*}script") or root.findall(".//{*}image"))


if __name__ == "__main__":
    unittest.main()
