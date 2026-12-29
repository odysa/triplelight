"""Portable negative controls for the released records."""

import copy
import lzma
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture as c
import metrics
import replay


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta, cls.raw = c.read(c.HERE)
        cls.bodies = replay.responses(cls.raw["bodies"])
        cls.plan, _, cls.cases = c.protocol.experiment("ordinary", c.portable_bins(cls.meta["binaries"]))
        cls.jobs = cls.raw["sessions"]["ordinary"]

    def test_archive_and_body(self):
        payload = (c.HERE / "readings.json.xz").read_bytes()
        for malformed in (payload + payload, payload[:-2]):
            with self.assertRaises((ValueError, lzma.LZMAError)):
                c.decompress(malformed)
        bodies = self.raw["bodies"].copy()
        bodies[next(iter(bodies))] += " "
        with self.assertRaises(ValueError):
            replay.responses(bodies)

    def test_query_schedule(self):
        for kind in ("arm", "order", "overlap", "duplicate"):
            jobs = list(self.jobs)
            first = jobs[0] = copy.deepcopy(jobs[0])
            if kind == "arm":
                first["arm"] = "G"
            elif kind == "order":
                first["calls"].reverse()
            elif kind == "duplicate":
                jobs.append(first)
            else:
                first["calls"][0]["start"] = first["ready"]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                replay.profile(self.plan, self.cases, jobs, self.bodies, set(), -1, "unused")

    def test_clock_answer_and_trace(self):
        session = next(j for j in self.jobs if j["arm"] == "G" and j["api"] == "ids" and not j["block"])
        sample = next(call for call in session["calls"] if call["case"] == "base")
        job = self.plan["schedule"][int(session["name"]) - 1]
        self.assertTrue(sample["trace"])
        for kind in ("short_clock", "swapped_body", "id_rows", "marker", "layout", "status"):
            bad = copy.deepcopy(sample)
            if kind == "short_clock":
                bad["wall"] = sample["record"]["ids_ns"] - 1
            elif kind == "swapped_body":
                bad["body"] = next(x["body"] for x in session["calls"] if x["case"] == "acyclic")
            elif kind == "id_rows":
                bad["record"]["id_rows"] += 1
            elif kind == "marker":
                bad["trace"] = ""
            elif kind == "layout":
                bad["trace"] = sample["trace"].replace("stack_bytes=", "stack_bytes=7")
            else:
                bad["record"]["status"] = "memory_limit"
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                replay.observation(job, self.cases["base"], bad, self.bodies, set(), 64)

    def test_http_failure(self):
        call = self.raw["sessions"]["stress"][0]["calls"][0]
        self.assertEqual(call["record"]["status"], "memory_limit")
        bad = dict(call, record=call["record"] | {"http_status": 200})
        with self.assertRaises(ValueError):
            replay.observation(dict(api="http"), {"policy": "pressure"}, bad, self.bodies, set(), 1)

    def test_no_silent_summary_drift(self):
        for left, right in [({"gm": 1.0}, {"gm": 1.0001}), (1, True), ([3], [4]), ({"x": 2}, {})]:
            with self.assertRaises(ValueError):
                replay.agree(left, right)
        report = copy.deepcopy(self.raw)
        report["report"]["results"]["stress"]["failures"].pop()
        with self.assertRaises(ValueError):
            metrics.tables(report)

    def test_loss_sign_and_denominators(self):
        # One tiny loss still counts even when the displayed GM rounds to one.
        a = [10**12] * 8
        b = a[:-1] + [a[-1] + 1]
        self.assertEqual(metrics.rates(a, b)[2:], (1, 1))
        self.assertEqual(metrics.rates(b, a)[2:], (0, 0))
        self.assertEqual(metrics.rates(a, a)[2:], (0, 0))
        with self.assertRaises(ValueError):
            metrics.rates(a, b[:-1])
        table, _ = metrics.tables(self.raw)
        for label, expected in [("ordinary", (23, 44, 182)), ("fan", (1, 32, 17))]:
            cells = [table[label, key] for key in metrics.PANELS]
            self.assertEqual(tuple(sum(r[k] for r in cells) for k in ("losses", "cases", "pairs")),
                             expected)


if __name__ == "__main__":
    unittest.main()
