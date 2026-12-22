"""Chain diagnostic invariants. The real graph and query corpus are unnecessary."""

from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from chain_driver import FIELDS, Guard, capture, pressure
from chain_plan import ARMS, QUOTAS, SPACE, open_panel, schedule
from chain_report import fixture_digest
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


if __name__ == "__main__":
    unittest.main()
