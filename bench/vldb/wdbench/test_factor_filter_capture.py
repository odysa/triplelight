"""The two reader cohorts share a binary and preserve every attempted or missing answer."""

from collections import Counter
from pathlib import Path
import unittest

from factor_compressed_receipts import read
from factor_filter_verified import FORECAST, PRIOR, REVISION
from factor_scope import digest

EVIDENCE = Path(__file__).resolve().parents[2] / "results/optional-filter"
PRIMARY = "83783789285e321c54485cce21cd8cd112aa1cce4004b171fe2199c8bdf1550d"
SPLIT = "595de0a39a91ccca3f541bf6226e38cdf2de9888f41fb9994c10f5228434a816"


class Capture(unittest.TestCase):
    def test_frozen_sources_and_all_denominators(self):
        lead = None
        for prefix, pin, n in [("", PRIMARY, 282), ("split-", SPLIT, 94)]:
            path = EVIDENCE / (prefix + "report.json")
            self.assertEqual(digest(path.read_bytes()), pin)
            data = read(path)
            self.assertEqual(data["forecast"], FORECAST)
            self.assertEqual(data["prior"], PRIOR)
            self.assertEqual(data["worker"]["revision"], REVISION)
            self.assertEqual(read(EVIDENCE / (prefix + "schedule.json")), data["frozen"])
            if lead is None:
                lead = data
            else:
                self.assertEqual(lead["worker"], data["worker"])
                self.assertEqual(lead["receipts"], data["primary"])
            self.assertEqual({k: v["assigned"] for k, v in data["groups"].items()},
                             dict(typed=26, blank=3, native=11, open=7))
            summary = data["all"]
            self.assertEqual(summary["assigned"], 47)
            self.assertEqual(sum(summary["agreement"].values()), 47)
            self.assertEqual(n, sum(mode["attempts"] for mode in summary["modes"].values()))
            for tag, mode in summary["modes"].items():
                for key in ("outcomes", "shutdown", "selections", "independent", "geometry"):
                    self.assertEqual(sum(mode[key].values()), 47)
                for key in ("outcomes", "shutdown", "selections", "independent", "geometry",
                            "projection", "provisional", "budget", "logical"):
                    total = Counter()
                    for group in data["groups"].values():
                        total.update(group["modes"][tag][key])
                    self.assertEqual(dict(total), mode[key])
                for key in ("plans", "samples", "lost_samples"):
                    self.assertEqual(sum(group["modes"][tag][key] for group in data["groups"].values()), mode[key])
                for reference in mode["compared"].values():
                    self.assertEqual(sum(reference["readers"].values()), 47)


class Denominators(unittest.TestCase):
    def setUp(self):
        from factor_filter_joint import MODES

        self.expected = dict(status="ok", count=17)
        self.rows = [dict(status="ok", shutdown="complete", number=17,
                          logical=dict(seeks=i + 1, counts=12, base_probes=i + 5, live=4),
                          physical={}, selection="declined")
                     for i in range(len(MODES))]

    def test_only_entirely_observed_matching_suffixes_are_comparable(self):
        from factor_filter_joint import partition_case

        self.assertEqual(partition_case(self.rows, self.expected), "common")
        self.assertEqual(partition_case(self.rows, dict(status="timeout")), "reference_unavailable")
        self.rows[-1]["logical"]["base_probes"] += 1
        self.assertEqual(partition_case(self.rows, self.expected), "different_suffix")
        self.rows[-1]["logical"]["base_probes"] -= 1
        self.rows[-1]["logical"]["live"] += 1
        self.assertEqual(partition_case(self.rows, self.expected), "different_suffix")
        self.rows[-1] = dict(status="timeout")
        self.assertEqual(partition_case(self.rows, self.expected), "incomplete")
        self.rows[1]["number"] += 1
        self.assertEqual(partition_case(self.rows, self.expected), "mismatch")

    def test_projection_and_scalar_signs_are_independent(self):
        from factor_filter_joint import difference

        before, after = self.rows[1], self.rows[0]
        after["physical"]["payload_bytes"] = 400
        self.assertEqual(difference(before, after), dict(
            work=-1, payload=400, pair="fewer probes, more payload", reader="declined to declined"))
        after["logical"]["base_probes"] -= 1
        with self.assertRaises(ValueError):
            difference(before, after)

    def test_missing_input_is_neither_a_complete_case_nor_a_timeout(self):
        from factor_filter_joint import partition_case

        with self.assertRaises(ValueError):
            partition_case(self.rows[1:], self.expected)
        del self.rows[2]["number"]
        self.assertEqual(partition_case(self.rows, self.expected), "incomplete")


class Observations(unittest.TestCase):
    def test_every_completed_scalar_and_frozen_prediction(self):
        answers, forecasts = Counter(), Counter()
        for name in ("report", "split-report"):
            for row in read(EVIDENCE / f"{name}.json")["all"]["modes"].values():
                answers.update(row["independent"])
                forecasts.update(row.get("forecast", {}))
                self.assertEqual(row["lost_samples"], 0)
                self.assertEqual(row["shutdown"], {"complete": 47})
                self.assertEqual(row["provisional"].get("Declined", 0), row["outcomes"].get("timeout", 0))
        self.assertEqual(answers, dict(match=369, worker_timeout=7))
        self.assertEqual(forecasts, dict(match=137, incomplete=4))

    def test_cross_control_pairs_preserve_tiers_and_all_exclusions(self):
        from factor_filter_joint import MODES

        path = EVIDENCE / "joint.json"
        self.assertEqual(digest(path.read_bytes()), "22b1960c3221c826fea9c4661b2dc9accb515d8a9013c351b6063c38c8cb1e21")
        data = read(path)
        self.assertEqual(data["sources"], dict(local=PRIMARY, split=SPLIT))
        self.assertEqual(data["target_folds"], {k: {"no_observed_target": 47} for k in MODES})
        body = data["all"]
        self.assertEqual(body["reasons"], dict(common=45, incomplete=2))
        self.assertEqual(body["excluded_outcomes"], dict(ok=9, timeout=7))
        self.assertEqual(data["attempts"], body["reasons"]["common"] * len(MODES)
                         + sum(body["excluded_outcomes"].values()))
        self.assertEqual({k: row["reasons"]["common"] for k, row in data["groups"].items()},
                         dict(typed=26, blank=3, native=9, open=7))
        for transition, result in body["differences"].items():
            parts = [row["differences"][transition] for row in data["groups"].values()]
            for key in ("cases", "probes", "payload_bytes"):
                self.assertEqual(sum(r[key] for r in parts), result[key])
            for key in ("directions", "readers"):
                self.assertEqual(sum((Counter(r[key]) for r in parts), Counter()), result[key])
                self.assertEqual(sum(result[key].values()), 45)

    def test_each_new_admission_removes_probes_and_adds_projection_work(self):
        all_cases = read(EVIDENCE / "joint.json")["all"]
        for start, charges, savings, extra in [("fence64", 29, 1118403, 28554203),
                                               ("hybrid64", 18, 990244, 21067300)]:
            split = start + "_split"
            p = all_cases["modes"][split]["projection"]
            self.assertEqual(p["parts_2"], charges)
            self.assertEqual(p["split_rollback"], 0)
            self.assertEqual(p["split_owner"], charges * 589184)
            self.assertEqual(p["split_borrowed"], charges * 459392)
            self.assertEqual(p["scratch_admitted"], charges * 1048576)
            self.assertEqual(all_cases["modes"][start]["projection"]["scratch_declined"], charges)
            pair = all_cases["differences"][f"{start} to {split}"]
            self.assertEqual(pair["probes"], -savings)
            self.assertEqual(pair["payload_bytes"], extra)
            self.assertEqual(pair["directions"], {"fewer probes, more payload": charges,
                                                   "equal probes, equal payload": 45 - charges})
            for mode in (start, split):
                self.assertEqual(all_cases["modes"][mode]["peak"]["maximum"], 720)
