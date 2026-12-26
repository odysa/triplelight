"""Frozen counter checks and deterministic post-discovery admission fixtures."""

import unittest

import comparisons
import full_packet
import hot_slots
import panel
import pressure
import receipts
from test_receipts import audit, synthetic


class SlotAccounting(unittest.TestCase):
    def test_unknown_native_bytes_and_two_output_widths(self):
        packet = full_packet.packet("target")
        proof = {}
        for arm in ("A", "D-fixed"):
            text = receipts.archive_files()[f"result/runs/00-{arm}/1/stdout"]
            raw = dict(
                proof=dict(log=list(map(receipts.decode, text.splitlines())), resources=dict(status="ok"))
            )
            verdicts = {phase: panel.verdicts(raw, phase, packet["gold"]) for phase in ("proof", "time")}
            rows = comparisons.events(dict(arm=arm, status="ok", trial=0), packet, raw, verdicts)
            proof[arm] = [v for v in hot_slots.explain(packet, raw, rows) if v["window"] == "proof"]
        self.assertEqual(
            [x["cache_requested_bytes"] for x in proof["A"]], [5_049_336, 5_049_336, 5_048_093, 4_281_458]
        )
        self.assertTrue(
            all(r["nominal_amplification"] is None and r["decoded_list_blocks"] is None for r in proof["A"])
        )
        for row, width in zip(proof["D-fixed"], (24, 24, 8, 8), strict=True):
            self.assertEqual(row["emitted_bytes"], 2_975_397 * width)
            self.assertEqual(row["nominal_amplification"], 19_293_959_304 / (2_975_397 * width))

    def test_list_accounting_and_timing_separation(self):
        run = synthetic(trials=1)
        rows = audit(run).hot_slots
        self.assertEqual(len(rows), 5 * 4 * 3)
        packed = [r for r in rows if r["arm"] == "D-lists"]
        for row in packed[:4]:
            self.assertEqual(row["decoded_list_blocks"], 1)
            self.assertEqual(row["directory_key_bytes"], 16)
            self.assertEqual(row["list_payload_bytes"], 0)
            self.assertEqual(row["forecast_read_bytes"], 36_000)
        self.assertTrue(all(r["decoded_list_blocks"] is None for r in packed[4:]))
        run["starts"][-1]["proof"]["log"][1]["read_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "list payload"):
            audit(run)


class Pressure(unittest.TestCase):
    def setUp(self):
        self.rows = {(r["scenario"], r["codec"]): r for r in pressure.report()["cases"]}

    def test_slip_reaches_the_bound_and_changes_feasibility(self):
        self.assertEqual(self.rows["aligned", "stride"]["auxiliary_bytes"], 188)
        packed = self.rows["single-slip", "packed"]
        stride = self.rows["single-slip", "stride"]
        self.assertEqual(packed["auxiliary_bytes"], packed["cap_bytes"])
        self.assertEqual(stride["candidates"][0]["entry_bytes"] + pressure.FRAME, stride["cap_bytes"] + 4)
        self.assertIsNone(stride["selected"])

    def test_prefix_and_demand_counterexamples(self):
        missed = self.rows["below-probe-floor", "stride"]
        self.assertEqual(missed["candidates"][0]["probe_read_bytes"], 8_128)
        self.assertEqual((missed["selected"], missed["best_key"]), (None, 0))
        for name in ("same-prefix-different-tail", "same-prefix-only-second-requested"):
            row = self.rows[name, "stride"]
            first, second = row["candidates"]
            for field in ("probe_read_bytes", "forecast_read_bytes", "entry_bytes"):
                self.assertEqual(first[field], second[field])
            self.assertEqual((row["selected"], row["best_key"]), (0, 1))
            self.assertGreater(row["extra_over_best_bytes"], 0)
        missed = self.rows["same-prefix-only-second-requested", "stride"]
        self.assertEqual(missed["admitted_read_bytes"] - missed["fixed_read_bytes"], 64)
        for n in (1, 4, 64):
            item = self.rows[f"repeat-{n}", "stride"]
            self.assertEqual(item["extra_over_best_bytes"], (n - 1) * 122_836)


if __name__ == "__main__":
    unittest.main()
