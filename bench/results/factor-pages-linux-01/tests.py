"""Rebuild all tables, independently check the estimands and reject damaged observations."""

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
import ledger
import replay

RESULTS = ledger.HERE / "results"


def read(path):
    with path.open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f))


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = ledger.load()
        cls.workers = cls.data[0]["workers"]
        cls.records = ledger.checked(*cls.data)
        cls.timed = {
            (j["api"], j["case"], j["block"], j["arm"]): w
            for w in cls.workers
            if (j := w["job"])["phase"] == "timed"
        }

    def test_tables(self):
        historical = {
            "blocks.csv",
            "failures.csv",
            "latency.csv",
            "pairs.csv",
            "summary.json",
            "work.csv",
        }
        recent = {"cases.csv", "resources.csv", "arms.csv", "comparisons.csv", "work_totals.csv"}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rebuilt"
            replay.render(out)
            self.assertEqual({f.name for f in out.iterdir()}, recent | {"historical"})
            self.assertEqual({f.name for f in (out / "historical").iterdir()}, historical)
            self.assertEqual({f.name for f in RESULTS.iterdir()}, recent)
            for name in historical:
                self.assertTrue(
                    (out / "historical" / name).read_bytes() == (ledger.ARCHIVE / name).read_bytes(),
                    name,
                )
            for name in recent:
                self.assertTrue((out / name).read_bytes() == (RESULTS / name).read_bytes(), name)
            with self.assertRaises(FileExistsError):
                replay.render(out)

    def test_gates(self):
        self.assertEqual(
            Counter((r["job"]["phase"], r["reason"]) for r in self.records),
            {
                ("diag", "ok"): 195,
                ("diag", "memory_limit"): 78,
                ("timed", "blocked"): 156,
                ("timed", "ok"): 390,
            },
        )
        self.assertEqual(
            sum(c.get("http_status") == 503 for r in self.records for c in r["details"]), 26
        )
        self.assertEqual(
            Counter(c["status"] for r in self.records for c in r["details"]),
            {"ok": 1755, "memory_limit": 78, "unissued": 624},
        )
        pairs = list(replay.pairings(self.records))
        self.assertEqual(Counter(p["credited"] for p in pairs), {True: 780, False: 858})
        for p in pairs:
            controls_passed = all(self.records[p[s]]["ok"] for s in ("control", "trial"))
            self.assertEqual(p["credited"], controls_passed)
            self.assertEqual("api_ratio" in p, controls_passed)
        paired = read(ledger.ARCHIVE / "pairs.csv")
        self.assertEqual(len(paired), 13 * 3 * 21 * 3)
        for p in paired:
            n = 0 if p["control"] in ("stock", "off") else 2
            self.assertEqual(int(p["credited_blocks"]), n)
            self.assertTrue(all(bool(v) == bool(n) for k, v in p.items() if "_ratio_" in k))
        self.assertFalse(
            any(r["control"] in ("stock", "off") for r in read(RESULTS / "comparisons.csv"))
        )

    def test_percentiles(self):
        for r in read(RESULTS / "arms.csv"):
            if r["group"] != "all":
                continue
            calls = [
                c
                for (api, case, block, arm), w in self.timed.items()
                if (api, arm) == (r["api"], r["arm"])
                for i, c in enumerate(w["details"])
                if r["period"] in ("all", "repeat" if i else "first")
            ]
            self.assertEqual(len(calls), int(r["scheduled"]))
            for clock in ("api", "wall", "exchange"):
                times = sorted(c[clock + "_ns"] for c in calls if c["valid"])
                for p in (50, 95, 99):
                    q = str(times[ceil(p * len(times) / 100) - 1]) if times else ""
                    self.assertEqual(r[f"{clock}_p{p}_ns"], q)

    def test_matched(self):
        groups = {"tail": [2, 3, 7, 8], "non_tail": [0, 1, 4, 5, 6, 9, 10, 11, 12], "all": range(13)}
        for r in read(RESULTS / "comparisons.csv"):
            if r["group"] not in groups:
                continue
            cases = groups[r["group"]]
            period = {"first": slice(0, 1), "repeat": slice(1, None), "all": slice(None)}[r["period"]]
            for clock in ("api", "wall"):
                trial, control = [], []
                for case in cases:
                    for block in (1, 2):
                        for side, row in (("trial", trial), ("control", control)):
                            details = self.timed[r["api"], case, block, r[side]]["details"]
                            row.append(sum(c[clock + "_ns"] for c in details[period]))
                ratios = [
                    sum(trial[i : i + 2]) / sum(control[i : i + 2]) for i in range(0, len(trial), 2)
                ]
                self.assertEqual(
                    int(r[clock + "_block_losses"]),
                    sum(a > b for a, b in zip(trial, control, strict=True)),
                )
                self.assertEqual(int(r[clock + "_case_losses"]), sum(x > 1 for x in ratios))
                self.assertEqual(r[clock + "_median_case"], format(median(ratios), ".12g"))
                self.assertEqual(r[clock + "_ratio_total"], format(sum(trial) / sum(control), ".12g"))

    def test_reported_values(self):
        lines = {
            line
            for line in (ledger.HERE / "README.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("|")
        }

        def present(*cells):
            self.assertIn("| " + " | ".join(cells) + " |", lines)

        arms = {
            (r["api"], r["arm"], r["period"]): r
            for r in read(RESULTS / "arms.csv")
            if r["group"] == "all" and r["admitted_slots"] != "0"
        }
        for (api, arm, period), r in arms.items():
            if period != "all":
                continue
            present(
                api,
                arm,
                " / ".join(f"{int(r[f'api_p{p}_ns']) / 1e6:,.2f}" for p in (50, 95, 99)),
                " / ".join(
                    f"{int(arms[api, arm, q]['api_p50_ns']) / 1e6:,.2f}" for q in ("first", "repeat")
                ),
                " / ".join(f"{float(r[c + '_qps']):.3f}" for c in ("api", "worker", "elapsed")),
                f"{int(r['rss_bytes']) / (1 << 20):.1f}",
            )
        estimates = {
            (r["group"], r["api"], r["trial"], r["control"], r["period"]): r
            for r in read(RESULTS / "comparisons.csv")
        }
        for trial, control in (
            ("rank", "on"),
            ("adaptive", "rank"),
            ("profile", "adaptive"),
            ("suffix", "profile"),
            ("suffix", "on"),
        ):
            obs = [estimates["all", api, trial, control, "all"] for api in ledger.APIS]
            present(
                f"{trial} / {control}",
                *(
                    " / ".join(f"{float(r[k]):.4f}" for r in obs)
                    for k in ("api_ratio_total", "api_median_case")
                ),
                *(" / ".join(r[k] for r in obs) for k in ("api_case_losses", "api_block_losses")),
            )
        for g in ("all", "tail", "non_tail"):
            for p in ("first", "repeat", "all"):
                ratios = [
                    estimates[g, api, "suffix", "profile", p]["api_ratio_total"] for api in ledger.APIS
                ]
                present(g, p, *(f"{float(x):.4f}" for x in ratios))
        for r in read(RESULTS / "work_totals.csv"):
            if r["group"] == "all":
                keys = (
                    "page_runs",
                    "page_rank_reads",
                    "page_profile_hits",
                    "page_profile_complete",
                    "page_suffix_used",
                )
                present(r["arm"], *(f"{int(r[k]):,}" if r[k] else "—" for k in keys))

    def reject(self, item, key, value, why):
        with (
            self.subTest(key=key),
            patch.dict(item, {key: value}),
            self.assertRaisesRegex(ValueError, why),
        ):
            ledger.checked(*self.data)

    def test_input_mutations(self):
        packet, origin, inventory, hooks = self.data
        self.reject(packet["limits"], "memory_mb", 2048, "resource policy")
        self.reject(inventory, "triples", 0, "snapshot")
        self.reject(packet["cases"][1], "offset", 0, "reference")
        self.reject(origin, "requests", list(reversed(origin["requests"])), "request order")
        self.reject(self.workers[273]["job"], "diagnostic", -1, "different treatment")
        self.reject(self.workers[273]["job"], "warmup", 1, "different treatment")
        self.reject(hooks[273], "resident_pso", "1", "cache observation")
        self.reject(hooks[273], "passes", "0", "preparation")

    def test_worker_mutations(self):
        blocked = self.timed["ids", 0, 1, "stock"]
        self.reject(blocked["details"][0], "status", "ok", "blocked call")
        refused = next(
            w for w in self.workers if w["reason"] == "memory_limit" and w["job"]["api"] == "http"
        )
        self.reject(refused["details"][0], "http_status", 200, "refusal details")
        w = self.timed["ids", 0, 1, "on"]
        self.reject(w, "rss_bytes", 0, "resource counters")
        self.reject(w, "call_span_ns", 1, "worker span")
        c = w["details"][3]
        self.reject(c, "api_ns", 0, "call clock")
        self.reject(c, "body", "0" * 64, "cross-arm or API difference")
        self.reject(c, "order", "0" * 64, "answer commitment")
        self.reject(c, "bag", "0" * 64, "answer commitment")
        self.reject(c, "same_order", False, "diagnostic drift")

    def test_algorithm_mutations(self):
        def trace(case, arm):
            slot = self.timed["ids", case, 1, arm]["job"]["diagnostic"]
            return self.workers[slot]["details"][0]["trace"]

        self.reject(trace(0, "on"), "page_rank_reads", 1, "rank reads")
        self.reject(trace(2, "adaptive"), "page_merge_runs", 1, "unexpected merge activity")
        self.reject(trace(1, "profile"), "page_profile_total", 1, "certified total")
        self.reject(trace(2, "suffix"), "page_suffix_weight", 0, "uncertified suffix")
        self.reject(trace(2, "suffix"), "page_skipped", 0, "wrong offset")
        self.reject(trace(4, "suffix"), "page_suffix_used", 1, "suffix eligibility")


if __name__ == "__main__":
    unittest.main(verbosity=2)
