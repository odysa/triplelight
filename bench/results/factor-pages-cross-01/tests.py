"""Check all table seals, denominator identities and representative mutations."""

from collections import Counter
import csv
from math import ceil
from pathlib import Path
from statistics import median
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import contract as p
import export
import replay
import rollup


def read(file):
    with file.open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f))


class Pilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet, cls.hooks = p.read("pilot")
        cls.workers = cls.packet["workers"]

    def test_pilot(self):
        cases, results = audit.checked("pilot", self.packet, self.hooks)
        self.assertEqual(len(cases), 13)
        self.assertEqual({r["job"]["case"] for r in results}, {1, 7, 12})
        self.assertEqual(Counter(r["reason"] for r in results), {"ok": 72, "memory_limit": 18})
        self.assertEqual(sum(r["details"][0].get("http_status") == 503 for r in results), 6)
        self.assertEqual(list(audit.matched(results)), [])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pilot"
            replay.replay(out, runs=("pilot",))
            self.assertEqual((out / "pilot" / "latency.csv").read_bytes(), b"")
            self.assertEqual((out / "pilot" / "pairs.csv").read_bytes(), b"")

    def reject(self, obj, key, value, why):
        with (
            self.subTest(key=key),
            patch.dict(obj, {key: value}),
            self.assertRaisesRegex(ValueError, why),
        ):
            audit.checked("pilot", self.packet, self.hooks)

    def test_registration(self):
        self.reject(self.packet, "trusted", False, "release")
        self.reject(self.packet["cases"][7], "offset", 0, "changed cases")
        self.reject(self.packet["limits"], "memory_mb", 2048, "resource budget")
        self.reject(self.packet["inventory"]["seg"]["bytes"], "graph.seg", 0, "changed inventory")
        self.reject(self.packet["receipts"], "plan_sha", "0" * 64, "receipt chain")
        self.reject(self.packet["builds"]["candidate"], "http", "0" * 64, "changed builds")
        self.reject(self.workers[1]["job"], "sent", "0" * 64, "assignment")
        self.reject(self.hooks[0], "passes", "1", "cache hook")
        self.reject(self.workers[0], "samples", 0, "resource counters")

    def test_answers(self):
        first = next(r for r in self.workers if r["ok"])["details"][0]
        failed = next(r for r in self.workers if not r["ok"] and r["job"]["api"] == "http")
        self.reject(failed, "ok", True, "gate")
        self.reject(failed["details"][0], "http_status", 200, "refusal")
        self.reject(first, "bag", "0" * 64, "reference fingerprint")
        self.reject(first, "order", "0" * 64, "reference fingerprint")
        self.reject(first, "columns", ["x1", "x3", "x2"], "projection")
        self.reject(first, "api_ns", 0, "clock")
        self.reject(first["factor"], "line_sha", "0" * 64, "trace line")
        self.reject(first["factor"], "line", "unexpected\n", "trace line")

    def test_diagnostics(self):
        def trace(arm):
            return next(
                r["details"][0]["trace"]
                for r in self.workers
                if r["job"]["arm"] == arm and r["job"]["case"] == 7
            )

        self.reject(trace("rank"), "page_skipped", 1, "wrong rank")
        self.reject(trace("profile"), "page_profile_total", 1, "profile cardinality")
        self.reject(trace("inc_suffix"), "page_suffix_fetched", 0, "suffix audit")
        self.reject(trace("inc_suffix"), "page_suffix_weight", 0, "out of range")
        self.reject(trace("inc_sparse"), "page_frontier_slots", 1, "frontier")
        self.reject(trace("inc_weighted"), "page_runs", 1, "rectangle work")

    def test_unbalanced_mock(self):
        # One usable side or order cannot silently enter a complete-case estimate.
        rows = [
            dict(slot=i, job=dict(arm="rank", case=0, diagnostic=i, block=(i // 2) + 1), ok=True)
            for i in range(4)
        ]
        pack = [(rows[0], rows[1], dict(credited=True)), (rows[3], rows[2], dict(credited=False))]
        info, retained = rollup.complete(pack, rows)
        self.assertEqual((info["checked_blocks"], info["balanced_blocks"]), (1, 0))
        self.assertIsNone(rollup.estimates(retained, "api_ns", "all")["ratio_total"])
        pack[1][2]["credited"] = True
        self.assertEqual(rollup.complete(pack, rows)[0]["balanced_blocks"], 2)
        pack[1] = (rows[2], rows[3], dict(credited=True))
        with self.assertRaisesRegex(ValueError, "unbalanced order"):
            rollup.complete(pack, rows)


class Full(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet, cls.hooks = p.read("full")
        cls.workers = cls.packet["workers"]
        cls.timed = {
            (j["arm"], j["case"], j["api"], j["block"]): w
            for w in cls.workers
            if (j := w["job"])["phase"] == "timed"
        }

    def test_original_and_added_tables(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "replay"
            replay.replay(out)
            for run in ("pilot", "full"):
                original = p.HERE / "evidence" / run
                self.assertEqual(
                    {f.name for f in original.iterdir()},
                    {*export.TABLES, "cache.csv", "original.sha256", "observations.json.gz"},
                )
                for name in export.TABLES:
                    self.assertEqual(p.sha(original / name), p.sha(out / run / name), name)
            expected = p.HERE / "results"
            self.assertEqual(
                {f.name: p.sha(f) for f in expected.iterdir()},
                {f.name: p.sha(f) for f in (out / "results").iterdir()},
            )
            with self.assertRaises(FileExistsError):
                replay.replay(out)

    def test_gate(self):
        _, records = audit.checked("full", self.packet, self.hooks)
        pairs = list(audit.matched(records))
        self.assertEqual(len(records), 1170)
        self.assertEqual(len(self.timed), 780)
        self.assertEqual(
            Counter((w["job"]["phase"], w["reason"]) for w in records),
            {
                ("diag", "ok"): 312,
                ("diag", "memory_limit"): 78,
                ("timed", "ok"): 624,
                ("timed", "blocked"): 156,
            },
        )
        self.assertEqual(
            Counter(c["status"] for w in records for c in w["details"]),
            {"ok": 2808, "memory_limit": 78, "unissued": 624},
        )
        self.assertEqual(Counter(v["credited"] for v in pairs), {True: 2184, False: 1326})
        self.assertEqual(
            Counter(v["kind"] for v in pairs if v["credited"]),
            {"layout": 234, "reader": 1014, "combined": 936},
        )
        for pair in pairs:
            admitted = all(records[pair[k]]["ok"] for k in ("trial", "control"))
            self.assertEqual(pair["credited"], admitted)
            self.assertEqual("api_ratio" in pair, admitted)

    def test_timing_mutations(self):
        on = self.timed["inc_profile", 0, "ids", 1]
        blocked = self.timed["off", 1, "http", 1]
        hook = next(h for h in self.hooks if h["passes"] != "0")
        for item, key, bad, why in (
            (on["job"], "block", 2, "assignment"),
            (on["job"], "diagnostic", 0, "assignment"),
            (on["details"][1], "same_body", False, "diagnostic drift"),
            (on["details"][2], "body", "0" * 64, "diagnostic drift"),
            (on, "call_span_ns", 0, "process duration"),
            (hook, "resident_seg_graph.seg", "1", "cache coverage"),
            (hook, "resident_v5_dictionary.unified", "1", "cache coverage"),
            (blocked["details"][0], "status", "ok", "unissued call"),
        ):
            with (
                self.subTest(key=key),
                patch.dict(item, {key: bad}),
                self.assertRaisesRegex(ValueError, why),
            ):
                audit.checked("full", self.packet, self.hooks)

    @staticmethod
    def selected(worker, period):
        return worker["details"][
            {"all": slice(None), "first": slice(1), "repeat": slice(1, None)}[period]
        ]

    def test_api_percentiles(self):
        for row in read(p.HERE / "results/arms.csv"):
            if row["group"] != "all":
                continue
            obs = [
                c["api_ns"]
                for (arm, case, api, block), w in self.timed.items()
                if (arm, api) == (row["arm"], row["api"]) and w["ok"]
                for c in self.selected(w, row["period"])
            ]
            self.assertEqual(int(row["credited"]), len(obs))
            for q in (50, 95, 99):
                expected = str(sorted(obs)[ceil(q * len(obs) / 100) - 1]) if obs else ""
                self.assertEqual(row[f"api_p{q}_ns"], expected)

    def test_report_numbers(self):
        data = p.HERE / "results"
        lines = (p.HERE / "README.md").read_text(encoding="utf8").splitlines()

        def table(*cells):
            text = "| " + " | ".join(cells) + " |"
            self.assertTrue(text in lines, text)

        arms = {
            (r["api"], r["arm"], r["period"]): r
            for r in read(data / "arms.csv")
            if r["group"] == "all" and r["credited"] != "0"
        }
        stats = {
            (r["api"], r["arm"]): r
            for r in read(data / "resources.csv")
            if r["phase"] == "timed" and r["run"] == "full"
        }
        for (api, arm, period), row in arms.items():
            if period != "all":
                continue
            table(
                api,
                arm,
                " / ".join(f"{int(row[f'api_p{q}_ns']) / 1e6:,.2f}" for q in (50, 95, 99)),
                " / ".join(
                    f"{int(arms[api, arm, e]['api_p50_ns']) / 1e6:,.2f}" for e in ("first", "repeat")
                ),
                " / ".join(f"{float(row[k + '_qps']):.2f}" for k in ("api", "worker")),
                f"{int(row['rss_bytes']) / (1 << 20):.1f}",
            )
            if arm in ("suffix", "inc_weighted"):
                table(
                    api,
                    arm,
                    f"{int(row['startup_p50_ns']) / 1e6:,.1f}",
                    *(
                        f"{float(stats[api, arm][k]) / (1 << 20):.1f}"
                        for k in (
                            "median_ready_rss_bytes",
                            "median_last_rss_bytes",
                            "median_io_read_delta_bytes",
                        )
                    ),
                    f"{float(row['elapsed_qps']):.3f}",
                )
        pairs = {
            (r["api"], r["trial"], r["control"], r["period"]): r
            for r in read(data / "comparisons.csv")
            if r["group"] == "all"
        }
        displays = [r.split(" | ")[0][2:] for r in lines if r.startswith("| inc_") and "/" in r]
        self.assertEqual(len(displays), 8)
        for name in displays:
            a, b = name.split(" / ")
            table(
                name,
                *(
                    " / ".join(f"{float(pairs[x, a, b, t]['api_ratio_total']):.3f}" for x in p.APIS)
                    for t in ("first", "repeat", "all")
                ),
                " / ".join(pairs[x, a, b, "all"]["api_cases_slower"] for x in p.APIS),
            )
        for r in read(data / "decomposition.csv"):
            if (r["group"], r["clock"], r["reader"], r["provider"]) == (
                "all",
                "api_all",
                "suffix",
                "inc_weighted",
            ):
                table(
                    r["api"],
                    *(f"{int(r[k]) / 1e9:.3f}" for k in ("v5_ns", "seg_ns", "provider_ns")),
                    *(
                        f"{int(r[k]) / 1e9:+.3f}"
                        for k in ("layout_delta_ns", "reader_delta_ns", "combined_delta_ns")
                    ),
                )

    def test_decomposition(self):
        rows = read(p.HERE / "results/decomposition.csv")
        self.assertEqual(len(rows), 270)
        for r in rows:
            self.assertEqual(r["common_blocks"], r["assigned_blocks"])
            a, b, c = (int(r[k + "_ns"]) for k in ("v5", "seg", "provider"))
            self.assertEqual(int(r["layout_delta_ns"]), b - a)
            self.assertEqual(int(r["reader_delta_ns"]), c - b)
            self.assertEqual(int(r["combined_delta_ns"]), c - a)
            self.assertEqual(r["layout_ratio"], format(b / a, ".12g"))
            self.assertEqual(r["reader_ratio"], format(c / b, ".12g"))
            self.assertEqual(r["combined_ratio"], format(c / a, ".12g"))
            source = r["group"]
            for value, arm in zip(
                (a, b, c), (r["reader"], "inc_" + r["reader"], r["provider"]), strict=True
            ):
                samples = [
                    w
                    for (reader, i, api, block), w in self.timed.items()
                    if reader == arm
                    and api == r["api"]
                    and source in ("all", self.packet["cases"][i]["id"])
                ]
                clock = r["clock"]
                if clock.startswith("api_"):
                    expected = sum(c["api_ns"] for w in samples for c in self.selected(w, clock[4:]))
                else:
                    expected = sum(w[clock + "_ns"] for w in samples)
                self.assertEqual(value, expected)

    def test_estimands(self):
        for r in read(p.HERE / "results/comparisons.csv"):
            if r["group"] != "all":
                continue
            self.assertEqual(int(r["planned_blocks"]), 26)
            if {r["trial"], r["control"]} & {"off", "inc_off"}:
                self.assertEqual(r["balanced_blocks"], "0")
                self.assertFalse(any(v for k, v in r.items() if "ratio" in k))
                continue
            self.assertEqual(int(r["balanced_blocks"]), 26)
            a, b = [], []
            for case in range(13):
                for block in (1, 2):
                    for side, row in (("trial", a), ("control", b)):
                        w = self.timed[r[side], case, r["api"], block]
                        row.append(sum(c["api_ns"] for c in self.selected(w, r["period"])))
            ratios = [sum(a[k : k + 2]) / sum(b[k : k + 2]) for k in range(0, 26, 2)]
            self.assertEqual(r["api_median_case"], format(median(ratios), ".12g"))
            self.assertEqual(r["api_ratio_total"], format(sum(a) / sum(b), ".12g"))
            self.assertEqual(int(r["api_cases_slower"]), sum(x > 1 for x in ratios))
            self.assertEqual(int(r["api_blocks_slower"]), sum(x > y for x, y in zip(a, b, strict=True)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
