"""Guard diagnostic parity, including unchanged failures and omitted work."""

import gzip
import json
import unittest

from contact_port import ARCHIVE, compare


class PortTests(unittest.TestCase):
    def setUp(self):
        self.panel = json.loads(gzip.decompress(ARCHIVE.read_bytes()))

    def test_pressure_set(self):
        report = compare(self.panel)
        self.assertEqual(report["attempts"], 461)
        self.assertEqual(sum(report["refusals"].values()), 24)
        pressure = sum(v for k, v in report["by_control"].items() if k.endswith("_pressure"))
        self.assertEqual(pressure, 37)

    def test_missing_decline(self):
        rows = self.panel["port"]
        rows.remove(next(row for row in rows if row[1]["fallback"]))
        with self.assertRaisesRegex(ValueError, "missing|attempt count"):
            compare(self.panel)

    def test_paid_event_changed(self):
        self.panel["port"][0][1]["events"] += 1
        with self.assertRaisesRegex(ValueError, "work changed"):
            compare(self.panel)

    def test_frontier_growth_changed(self):
        self.panel["port"][0][1]["frontier_slots"] += 1
        with self.assertRaisesRegex(ValueError, "frontier counters"):
            compare(self.panel)


if __name__ == "__main__":
    unittest.main()
