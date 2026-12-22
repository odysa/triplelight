"""Chain diagnostic invariants. The real graph and query corpus are unnecessary."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from chain_driver import FIELDS, Guard, capture, pressure
from chain_plan import ARMS, QUOTAS, RESULTS, SPACE, open_panel, schedule
from chain_report import fixture_digest, load, receipts, verify
from component_driver import METRICS, header
from component_plan import MODES, stamp


class Registered(unittest.TestCase):
    def test_no_omissions_across_all_crossings(self):
        plan, jobs, db = open_panel(None, None)
        self.assertIsNotNone(db)
        self.assertEqual(len(set(schedule())), len(list(schedule())))
        self.assertEqual(set(schedule()), {(cap, d, i, a) for cap in QUOTAS for d in MODES
                                           for i in range(3) for a in ARMS})
        self.assertEqual([j.rows for j in jobs], [fixture_digest(i)[0] for i in range(3)])
        self.assertEqual(sum(plan["syntax"]["prior"].values()), plan["syntax"]["admitted"])

    def test_legacy_header_retains_the_original_names(self):
        line = b"memory_limit 0 0 none " + b" ".join(str(i).encode() for i in range(25)) + b"\n"
        original, chain = header(line), header(line, FIELDS)
        self.assertEqual(list(original["metrics"]), METRICS)
        self.assertEqual(list(chain["metrics"]), FIELDS)
        self.assertEqual(original["metrics"]["work"], 2)
        self.assertEqual(chain["metrics"]["work"], 0)
        self.assertEqual(chain["metrics"]["peak"], original["metrics"]["peak"])
        with self.assertRaises(ValueError):
            header(line.replace(b" 24\n", b" -1\n"), FIELDS)

    def test_pressure_is_checked_and_latched_before_launch(self):
        with tempfile.TemporaryDirectory() as root:
            config = SimpleNamespace(output=Path(root) / "capture", stop=None)
            plan, jobs, db = open_panel(None, None)
            with patch("chain_driver.pressure", return_value="memory_guard") as check:
                data = capture(config, jobs, db, dict(plan=stamp(plan)))
            check.assert_called_once()
            self.assertEqual(data["processes"], [])
            self.assertEqual(Counter(r["status"] for r in data["samples"]), {"memory_guard": 48})
            self.assertEqual(pressure(root, 0), "deadline_guard")
            with patch("chain_driver.shutil.disk_usage", return_value=SimpleNamespace(free=SPACE - 1)):
                self.assertEqual(pressure(root, None), "disk_guard")
            g = Guard(root, None)
            with patch("chain_driver.pressure", side_effect=OSError):
                self.assertEqual(g.check(), "monitor_error")
            self.assertEqual(g.check(), "monitor_error")


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(RESULTS / "synthetic.json.gz")
        cls.plan, cls.jobs, _ = open_panel(None, None)

    def replay(self, record):
        return receipts(record, self.plan, self.jobs, True)

    def test_real_frame_decoder_and_complete_fixture_bag(self):
        result = self.replay(self.data)
        verify(result)
        self.assertEqual(result["processes"]["clean"], 4)
        self.assertEqual(sum(v["complete_delivery"] for v in result["cells"].values()), 24)
        for name, cell in result["cells"].items():
            self.assertEqual("total" in cell, name.startswith("connected/"))

    def test_disallowed_transcript_edits(self):
        for mutation in ("delete", "swap", "nonce", "process", "header"):
            candidate = deepcopy(self.data)
            rows = candidate["samples"]
            if mutation == "delete":
                rows.pop()
            elif mutation == "swap":
                rows[:2] = rows[1::-1]
            elif mutation == "nonce":
                rows[1]["opening"] = rows[0]["opening"]
            elif mutation == "process":
                candidate["processes"].pop()
            else:
                rows[0]["metrics"].pop("work")
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.replay(candidate)

    def test_wrong_answers_and_resource_regressions_remain_visible(self):
        for mutation in ("wrong_hash", "length", "leak", "over", "disabled", "sum"):
            candidate = deepcopy(self.data)
            first = candidate["samples"][0]
            if mutation == "wrong_hash":
                first["typed"][1] = "0"*64
            elif mutation == "length":
                first["rows"] += 1
            elif mutation == "leak":
                first["metrics"]["reserved"] = 1
            elif mutation == "over":
                first["metrics"]["peak"] = (32 << 20) + 1
            elif mutation == "disabled":
                first["decision"] = "complete"
            else:
                first["metrics"]["work"] += 1
            result = self.replay(candidate)
            self.assertTrue(result["issues"])
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                verify(result)

    def test_previous_component_protocol(self):
        import json

        baseline = json.loads((RESULTS / "compatibility.json").read_bytes())
        self.assertEqual(baseline["format"], "component-compat-v1")
        self.assertFalse(baseline["issues"])
        self.assertEqual(baseline["binaries"][0], "7fd843bd09f43832c2c585f06d5ac7270be1dde289e222144c5dd8c2e79087bb")
        self.assertEqual(len(set(baseline["binaries"])), 2)
        self.assertEqual({r["label"] for r in baseline["results"]},
                         {"gap-small", "first-small", "duplicate-small", "direct-small"})
        self.assertEqual(len(baseline["results"]), 4)
        for row in baseline["results"]:
            self.assertEqual(row["assignments"], 8)
            self.assertEqual(row["legacy"], row["current"])

    def test_singleton_totals_and_lost_tickets_fail_public_review(self):
        for field in ("pool", "ticket", "source"):
            record = self.replay(self.data)
            if field == "pool":
                record["cells"]["control/32/ids/off"]["total"] = {}
            elif field == "ticket":
                record["commitments"].pop()
            else:
                record["metadata"]["plan"] = "a"*64
            with self.assertRaises(ValueError):
                verify(record)

if __name__ == "__main__":
    unittest.main()
