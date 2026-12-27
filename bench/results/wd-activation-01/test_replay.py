"""Offline adversarial checks. No query text, network, database or event streams."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from activation import ROOT, load, verify
from replay import ADD, batches, queries, totals, workers, verify_tables


class TestCapture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load()

    def test_tables(self):
        verify_tables(self.data, ROOT / "tables")
        self.assertEqual(len(list(queries(self.data))), 140)
        self.assertEqual(len(list(batches(self.data))), 154)
        self.assertEqual(len(list(workers(self.data))), 20)
        self.assertEqual(sum(b["eligible"] for b in batches(self.data)), 140)

    def test_pin(self):
        with TemporaryDirectory() as x:
            f = Path(x) / "data"
            f.write_bytes((ROOT / "observations.jsonl").read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "capture pin"):
                load(f)

    def test_controlled_denominators(self):
        q = list(totals(self.data))
        for i in range(0, 42, 3):
            a, b, c = q[i : i + 3]
            for key in (
                *ADD,
                "attempts",
                "match",
                "incomplete",
                "fallback",
                "activated",
                "fixed",
                "eligible",
            ):
                self.assertEqual(a[key], b[key] + c[key])
            self.assertEqual(
                a["max_batch_peak_bytes"], max(b["max_batch_peak_bytes"], c["max_batch_peak_bytes"])
            )
            self.assertEqual((a["match"], a["fixed"], a["fallback"]), (9, 1, 0))
            self.assertEqual(a["activated"], 0 if a["policy"] == "observe" else 10)
            self.assertEqual(c["incomplete"], 1)
            self.assertEqual(
                (a["rows"], a["eligible_rows"], b["pairs"], c["pairs"]), (27227315, 27227058, 3429, 413014)
            )
            if a["policy"] == "observe":
                self.assertIsNone(a["scheduler_share"])
                self.assertIsNone(a["probe_ns_per_call"])
            else:
                self.assertAlmostEqual(
                    float(a["scheduler_share"]),
                    a["scheduler_ns"] / (a["probe_ns"] + a["scheduler_ns"]),
                    places=8,
                )

    def test_loss_and_failures(self):
        fails = [q for q in queries(self.data) if q["status"] != "ok"]
        self.assertEqual(
            Counter(q["status"] for q in fails), {"timeout": 2, "oversized_bytes": 6, "oversized_rows": 6}
        )
        self.assertEqual(sum(q["events"] > 0 for q in fails), 12)
        self.assertEqual(sum(q["result_rows"] == 0 for q in queries(self.data)), 14)
        self.assertTrue(all(q["result_rows"] is None for q in fails))

    def test_order_and_privacy(self):
        data = deepcopy(self.data)
        data[1]["samples"][0]["typed"] = []
        with self.assertRaisesRegex(ValueError, "fields"):
            verify(data)
        data = deepcopy(self.data)
        data[0], data[-1] = data[-1], data[0]
        with self.assertRaisesRegex(ValueError, "order"):
            verify(data)
        data = deepcopy(self.data)
        data[1]["samples"].pop(5)
        with self.assertRaisesRegex(ValueError, "sample count"):
            verify(data)

    def test_false_control(self):
        data = deepcopy(self.data)
        data[0]["samples"][0]["trace"]["batches"][0]["events"] = 1
        with self.assertRaisesRegex(ValueError, "inactive"):
            verify(data)
        for k, v in (
            ("fallback", True),
            ("eligible", False),
            ("strategy", "paired"),
            ("rounds", 0),
            ("probe_ns", True),
            ("scheduler_ns", -1),
            ("sources", 0),
        ):
            data = deepcopy(self.data)
            data[1]["samples"][0]["trace"]["batches"][0][k] = v
            with self.subTest(key=k), self.assertRaises(ValueError):
                verify(data)

    def test_fixed_and_incomplete(self):
        data = deepcopy(self.data)
        data[0]["samples"][3]["trace"]["batches"].pop()
        with self.assertRaisesRegex(ValueError, "dispatch denominator"):
            verify(data)
        data = deepcopy(self.data)
        data[2]["samples"][5]["reference"] = "match"
        with self.assertRaisesRegex(ValueError, "assignment outcome"):
            verify(data)
        data = deepcopy(self.data)
        data[1]["samples"][6]["start"] = 1
        with self.assertRaisesRegex(ValueError, "segment assignment"):
            verify(data)

    def test_preserve_inverted_measurement(self):
        data = deepcopy(self.data)
        ready = data[1]["workers"][1]["ready"]
        self.assertEqual(ready["current_bytes"] - ready["peak_bytes"], 69632)
        ready["peak_bytes"] = ready["current_bytes"]
        with self.assertRaisesRegex(ValueError, "recorded memory inversion"):
            verify(data)

    def test_mode_agreement_with_fixed_sum(self):
        data = deepcopy(self.data)
        rows = data[1]["samples"]
        for i, d in ((0, -1), (1, 1)):
            rows[i]["trace"]["batches"][0]["edges"] += d
        with self.assertRaisesRegex(ValueError, "interface counters"):
            verify(data)

    def test_work_reversal(self):
        full = {(q["mode"], q["policy"], q["scope"]): q for q in totals(self.data)}
        for mode in ("ids", "http"):

            def value(policy, scope):
                return full[mode, policy, scope]["events"]

            self.assertLess(value("heuristic", "all"), value("forward", "all"))
            self.assertGreater(value("heuristic", "without_143"), value("forward", "without_143"))


if __name__ == "__main__":
    unittest.main()
