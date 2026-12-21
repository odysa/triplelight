"""Corrupt both the physical and logical portions of a rank-column receipt."""
import json
from pathlib import Path
import unittest

from domain_pages import verify

ROOT = Path(__file__).resolve().parents[2] / "results/crj-domain-pages"


class DomainPages(unittest.TestCase):
    def test_changed_charge_or_code(self):
        for key in ("requested", "reserved", "span_pages", "span_seeks", "code_width", "multi", "row_bytes"):
            with self.subTest(key=key):
                data = json.loads((ROOT / "wd-128.json").read_bytes())
                data["rows"]["packed"][0]["domain"][0][key] += 1
                with self.assertRaises(ValueError):
                    verify(data)

    def test_changed_order(self):
        for key in ("trace_sha256", "demand_sha256", "ordered", "typed"):
            with self.subTest(key=key):
                data = json.loads((ROOT / "wd-128.json").read_bytes())
                data["rows"]["byte"][1][key] = data["rows"]["byte"][0][key]
                with self.assertRaises(ValueError):
                    verify(data)

    def test_missing_pressure_or_refusal(self):
        data = json.loads((ROOT / "wd-16.json").read_bytes())
        data["rows"]["bits"][1]["batches"][0]["events"] = 1
        with self.assertRaisesRegex(ValueError, "unexpected fallback"):
            verify(data)
        data["rows"]["bits"].pop()
        with self.assertRaisesRegex(ValueError, "changed cohort"):
            verify(data)
