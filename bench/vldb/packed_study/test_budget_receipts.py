"""Re-run the registered grant predictions and verify all refusals and read-volume deltas."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from budget_plan import ARMS, PRESSURE
from budget_release import digest, envelope, read, replay


PATH = Path(__file__).resolve().parents[2] / "results/vldb-packed-budget/observations.json.gz"


class NativeBudgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(PATH)
        cls.report = replay(cls.data)

    def test_exact_archive(self):
        self.assertEqual(sha256(PATH.read_bytes()).hexdigest(), "cf05a5b6e74c51848bc5388edbc8aed4f5db2d8ff5539743b4c009986a83416c")
        self.assertEqual(self.data["worker"]["sha256"], "d4e74cc5f4680ebfb6ec8ffed86f7ae9253db7e02515eae86bd193dd36a731d0")
        self.assertEqual(digest(self.report), "457748a2f12599d88ab892f42dc85fde51cd93c8f4b24e314b6564caca7a96e8")
        self.assertEqual(self.report["status"], {"ok": 14})
        self.assertEqual(self.report["failures"], [])
        self.assertEqual(self.report["forecast_errors"], [])
        self.assertEqual(self.report["controls"], {"split_frame": True, "262144": True})

    def test_all_calls(self):
        totals = self.report["arms"]
        self.assertEqual([totals[a]["calls"] for a in ARMS], [84]*14)
        for a in ARMS:
            self.assertEqual(totals[a]["packed"] + totals[a]["scalar"], 84)
            self.assertEqual(totals[a]["declined"], 0 if a == "cursor" else totals[a]["scalar"])
            for held in PRESSURE:
                subset = self.report["pressures"][a]["anchor" if held is None else str(held)]
                self.assertEqual(subset["calls"], 12)
        self.assertEqual([totals[a]["packed"] for a in ARMS],
                         [0, 34, 84, 84, 76, 76, 74, 74, 66, 58, 50, 42, 34, 34])
        self.assertEqual([totals[a]["source_reads"] for a in ARMS],
                         [0, 34, 84, 84, 104, 104, 100, 100, 78, 64, 54, 44, 34, 34])

    def test_refuse_altered_receipts(self):
        for before, after in (
            ("budget_reply packed=0 count=1024", "budget_reply packed=0 count=1023"),
            ("budget_begin name=one", "budget_begin name=wide"),
            ("stage=discovery lane=0", "stage=direct lane=0"),
            ("borrowed=0 seeks=1025", "borrowed=1 seeks=1025"),
        ):
            altered = deepcopy(self.data)
            events = altered["results"][0]["events"]
            i = next(j for j, v in enumerate(events) if before in v)
            events[i] = events[i].replace(before, after)
            with self.assertRaises(ValueError):
                replay(altered)

    def test_preserve_missing_arm(self):
        altered = deepcopy(self.data)
        altered["results"][-1].update(status="timeout", events=[])
        altered["outcomes"] = {"ok": 13, "timeout": 1}
        report = replay(altered)
        self.assertEqual(report["failures"], [dict(arm="262144", status="timeout")])
        self.assertNotIn("262144", report["arms"])

    def test_read_and_pressure_costs(self):
        contrasts = self.report["contrasts"]
        shared = contrasts["frame-split"]["shared"]
        self.assertEqual(shared["reads"]["total"], 28)
        self.assertEqual(shared["credits"]["total"], -4265136)
        self.assertEqual(shared["bytes"]["equal"], 76)
        self.assertEqual(self.report["arms"]["frame"]["borrowed"], 0)
        changed = contrasts["frame-off"]["changed"]
        self.assertEqual(changed["reads"]["total"], -93537)
        self.assertEqual(changed["bytes"]["total"], 6110195)
        self.assertEqual(changed["bytes"]["higher"], 42)
        fallback = contrasts["frame-cursor"]
        self.assertEqual(fallback["first"]["reads"]["lower"], 38)
        self.assertEqual(fallback["repeat"]["reads"]["higher"], 26)
        for case in self.report["replacement"]:
            self.assertEqual(case["initial_seen"], case["first"]["bytes"]["total"])
            self.assertEqual(case["repeat_zero"], case["repeat"]["reads"]["higher"])

    def test_prices_at_all_switches(self):
        choices = self.report["arms"]
        for who in ("all", "local"):
            items = {k: v for k, v in choices.items() if who == "all" or not v["borrowed"]}
            frontier = self.report["prices"]["paired"][who]
            for price in (*range(1001), 1 << 40):
                scores = {k: x["bytes"] + price*x["reads"] for k, x in items.items()}
                best = {k for k, score in scores.items() if score == min(scores.values())}
                self.assertEqual(best, {k for k, (a, b) in frontier.items()
                                        if a <= price and (b is None or price <= b)})
        tie = dict(a=dict(bytes=0, reads=1), b=dict(bytes=4, reads=0), c=dict(bytes=5, reads=0))
        self.assertEqual(envelope(tie), dict(a=[0, 4], b=[4, None]))
        self.assertEqual(self.report["prices"]["repeat"]["local"]["16384"], [185, None])
