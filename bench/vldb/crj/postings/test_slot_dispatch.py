import unittest

from . import slot_dispatch as audit, slot_pressure as pressure


class ReversibleReplay(unittest.TestCase):
    def ledger(self):
        return audit.read_ledger(audit.DIRECTORY / "runs.jsonl")

    def test_every_layout_reproduces_counters_bags_and_complete_order(self):
        summary = audit.compare(self.ledger())
        self.assertEqual(summary["runs"], 200)
        for mode, totals in summary["totals"].items():
            self.assertEqual(totals["answers"], 732075)
            if mode.startswith("slot"):
                self.assertEqual(totals["released"], 3403440)
                self.assertEqual(totals["replay_bytes"], 0)
                self.assertEqual(totals["events"], summary["totals"][audit.baseline(mode)]["events"])

    def test_consistent_totals_do_not_excuse_worker_or_order_changes(self):
        for field in ("ordered_raw", "edges", "scratch_bytes", "replay_bytes"):
            data = self.ledger()
            row = next(r for r in data["runs"] if r["policy"] == "slotbits-cycle-priced4")
            row[field] = "1"*64 if field == "ordered_raw" else row[field]+1
            if field == "scratch_bytes":
                row["peak_bytes"] += 1
            with self.assertRaises(ValueError):
                audit.compare(data)

    def test_boundary_grid_uses_the_previous_peak(self):
        controls, budgets = pressure.design(self.ledger())
        self.assertEqual(sum(map(len, budgets.values())), 20)
        for mode in pressure.MODES:
            first = (controls[mode]["peak_bytes"]+pressure.MIB-1)//pressure.MIB
            for budget in (first-1, first):
                self.assertIn(mode, budgets[budget])

    def test_refusals_cannot_be_omitted_or_claim_results(self):
        import json

        rows = list(map(json.loads, (audit.DIRECTORY / "pressure.jsonl").read_bytes().splitlines()))
        self.assertEqual(pressure.verify(self.ledger(), rows)["attempts"], 20)
        for damaged in (rows[1:], [dict(rows[0], fallback=False), *rows[1:]],
                        [dict(rows[0], typed=rows[1]["typed"]), *rows[1:]],
                        [dict(rows[0], scratch_bytes=0), *rows[1:]]):
            with self.assertRaises(ValueError):
                pressure.verify(self.ledger(), damaged)

    def test_initial_selection_prefix_is_separate_and_complete(self):
        import json
        from .slot_stopped import verify

        stopped = json.loads((audit.DIRECTORY / "stopped.json").read_bytes())
        self.assertEqual(verify(stopped), {"ok": 9, "memory_limit": 7})
        stopped["attempts"][0]["typed"][0] += 1
        with self.assertRaises(ValueError):
            verify(stopped)
        stopped["attempts"].pop(0)
        with self.assertRaises(ValueError):
            verify(stopped)
