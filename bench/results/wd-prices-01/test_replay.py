"""Invented observations. No timings, measured rows or graph data are used."""
from collections import Counter
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fence
import replay
import bid_schema as s
import bid_report as report
import bid_projection as projection
import bid_table as table
from lx_schema import CONTROLS

SIZES = (9, 189, 234, 209, 21_220, 709_993, 0, 198, 10, 13)
LEFT, RIGHT = report.PRIMARY


def snapshot(peak, delta=False):
    suffix = "_delta" if delta else ""
    counters = {k + suffix: 0 for k in ("pgmajfault", "read_bytes", "max_events", "oom", "oom_kill")}
    return dict(current_bytes=10, peak_bytes=peak, anon_bytes=1, file_bytes=2, **counters)


def fake_row(a, i, wrong):
    api, cache, b, p = (a[k] for k in ("mode", "cache", "block", "policy"))
    n = 10 * b + i + 1
    if p == LEFT:
        n = 2 * (100 + b)
    if p == RIGHT:
        n = (3 if i == 0 else 4 if i in (1, 2) else 1) * (100 + b)
    if p == "forward" and b == 5 and i == 7:
        n = 0
    row = dict(case=s.CASES[i], mode=api, start=1, cgroup=snapshot(30 + i, True),
               wall_ns=n + 100, status="ok", reference="match")
    clock = api + "_ns"
    row[clock] = n
    event = (api, cache, b, p, i)
    if event == ("ids", "cold", 1, "stock", 5):
        row.update(status="timeout")
    elif event == ("ids", "cold", 2, RIGHT, 1):
        row.update(status="memory_limit")
    elif event == ("http", "cold", 0, "stock", 9):
        row.update(status="client_timeout", aborted=True, worker_exit=-15)
        del row[clock]
    elif event == ("http", "repeat", 2, "forward", 4):
        row.update(status="oversized_rows", observed_rows=1_000_001, bytes=100)
    elif event == ("http", "cold", 3, "paired", 6):
        row.update(status="timeout", http_status=503)
    elif event == ("ids", "repeat", 4, "main-meeting", 9):
        row.update(status="oversized_bytes", id_rows=123)
    elif event == ("ids", "repeat", 5, "main-meeting", 7):
        row.update(status="worker_oom", aborted=True, worker_exit=-9)
        del row[clock]
        row["cgroup"].update(oom_kill_delta=1, oom_delta=1)
    elif event == ("http", "cold", 4, "forward", 8):
        row.update(status="invalid_answer")
        del row[clock]
    elif event == ("ids", "repeat", 6, "meeting", 9):
        row.update(status="transport_error", aborted=True, worker_exit=None)
        del row[clock]
    else:
        row.update(typed_rows=SIZES[i], bytes=128 + SIZES[i] * 64)
        if api == "ids":
            row.update(id_rows=SIZES[i])
        if wrong and event == ("ids", "cold", 3, "heuristic", 2):
            row.update(reference="mismatch")
    if row["status"] != "ok":
        row["reference"] = "incomplete"
    return row


def fake_session(a, wrong):
    rows = [fake_row(a, i, wrong) for i in range(10)]
    workers = []
    for i, r in enumerate(rows):
        r["start"] = len(workers) + 1
        if r.get("aborted") or i == 9:
            end = snapshot(40 + a["block"])
            if r["status"] == "worker_oom":
                end.update(oom=1, oom_kill=1)
            workers.append(dict(mode=a["mode"], start=r["start"], controls=dict(CONTROLS),
                                reason=r["status"] if r.get("aborted") else "complete",
                                worker_exit=r.get("worker_exit") or -15,
                                ready=snapshot(20), final=end))
    return dict(a, samples=rows, workers=workers, before=[0] * 6, after=[1] * 6, peer={},
                advice=a["cache"] == "cold", before_ns=50, after_ns=51,
                gap_ns=12 if a["position"] else None, elapsed_ns=1_000_000, bracket_ns=1_100_000,
                rc=int(any(r["reference"] == "mismatch" for r in rows)))


def fake_panel(wrong=True):
    panel = [fake_session(a, wrong) for b in s.BLOCKS for a in s.assignments(b)]
    idx = {(r["block"], r["policy"], r["mode"], r["cache"]): r["samples"] for r in panel}
    for z in panel:
        b, p, m, c = (z[k] for k in ("block", "policy", "mode", "cache"))
        for axis, active, key in (("ids", m == "http", (b, p, "ids", c)),
                                  ("cold", c == "repeat", (b, p, m, "cold"))):
            if active:
                grades = []
                for x, y in zip(idx[key], z["samples"], strict=True):
                    refs = {x["reference"], y["reference"]}
                    grades.append("incomplete" if "incomplete" in refs else
                                  "agree" if refs == {"match"} else "mismatch")
                z["peer"][axis] = grades
    return panel


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = fake_panel()
        cls.raw = b"".join(map(s.encoded, cls.panel))
        cls.result = report.summarize(projection.sanitized(cls.raw, s.digest(cls.raw)))

    def test_design(self):
        for api in s.MODES:
            neighbors = Counter()
            for b in s.BLOCKS:
                seq = [p for p, m in s.order(b) if m == api]
                neighbors.update(zip(seq, seq[1:]))
            self.assertEqual(neighbors, Counter(permutations(s.ARMS, 2)))

    def test_denominators(self):
        z = self.result
        self.assertEqual((z["sessions"], z["attempted"], z["verified"]), (576, 5760, 5750))
        self.assertEqual(z["reference"], {"match": 5750, "mismatch": 1, "incomplete": 9})
        self.assertEqual(z["statuses"]["client_timeout"], 1)
        self.assertEqual(z["statuses"]["timeout"], 2)
        self.assertEqual(z["strata"]["ids.repeat"]["arms"]["main-meeting"]["kills"], 1)
        self.assertEqual(z["strata"]["ids.repeat"]["arms"]["main-meeting"]["restarts"], 1)
        arm = z["strata"]["http.repeat"]["arms"]["stock"]
        self.assertEqual(arm["verified_primary"],
                         dict(n=120, zero=0, sum_ns=7260, p50_ns=60, p95_ns=114, p99_ns=119))
        self.assertEqual(arm["verified_qps"], "10000.000000000")
        self.assertEqual(table.rate(arm["verified"], arm["total_bracket_ns"]), "9090.909090909")

    def test_missing_and_partial_pairs(self):
        cell = self.result["strata"]["ids.cold"]
        p = cell["contrasts"][RIGHT + "_vs_" + LEFT]
        self.assertEqual(len(cell["common_cases"]), 7)
        self.assertEqual(len(p["pair_specific_cases"]), 9)
        self.assertEqual(p["by_case"][s.CASES[0]]["slower"], 0)  # exactly 1.5x
        self.assertEqual(p["by_case"][s.CASES[1]]["slower"], 11)
        for cases, count in [(s.CASES, 23), (p["pair_specific_cases"], 12), (cell["common_cases"], 0)]:
            self.assertEqual(table.crossing_counts(p, cases)[0], count)
        self.assertEqual(p["common"]["wins"], 12)
        self.assertEqual(p["common"]["geometric_mean"], "1.555555556")
        self.assertEqual(p["common"]["leave_out_geomeans"]["low"], "1.555555556")
        other = cell["contrasts"]["meeting_vs_stock"]
        self.assertIsNone(other["focal"])
        self.assertEqual(other["by_case"][report.FOCAL]["n"], 11)

    def test_zero_and_empty(self):
        r = report.series([(7, 0), (0, 2)] + [(1, 1)] * 10)
        self.assertIsNone(r["ratios"][0])
        self.assertNotIn("geometric_mean", r)
        self.assertNotIn("median", r)
        self.assertEqual(r["ties"], 10)
        left = [dict(samples=[dict(reference="incomplete", case=q) for q in s.CASES]) for _ in s.BLOCKS]
        for record in left:
            for row in record["samples"]:
                row["status"] = "timeout"
        p = report.comparison(left, left, [])
        for key in ("common", "pair_specific", "focal"):
            self.assertIsNone(p[key])

    def test_views(self):
        arms = table.arms(self.panel, self.result).splitlines()
        self.assertEqual(len(arms), 49)
        rows = table.contrasts(self.result).splitlines()
        self.assertEqual(len(rows), 264 * 3 + 1)
        details = table.by_case(self.result).splitlines()
        self.assertEqual(len(details), 2640 + 1)
        errors = table.failures(self.panel).splitlines()
        self.assertEqual(len(errors), 10 + 1)
        self.assertTrue(any("\tclient_timeout\tincomplete\tNA\t" in r for r in errors))
        self.assertTrue(any("\tok\tmismatch\t" in r for r in errors))
        self.assertIn("Correctness gate failed", table.markdown(self.result))
        record = dict(kind="synthetic", sessions=s.digest(self.raw), report=s.digest(s.encoded(self.result)))
        summary = replay.readme(record, self.result)
        self.assertIn("Synthetic fixture only", summary)
        self.assertIn("All timings are diagnostic only", summary)
        self.assertIn(record["report"], summary)
        events = table.tails(self.result).splitlines()
        self.assertTrue(any(r.endswith("\t1") for r in events[1:]))
        counts = sum(len(p["individual_gt_1_5x"]) for _, _, p in table.pairs(self.result))
        self.assertEqual(len(events), counts + 1)

    def test_pin_and_redaction(self):
        self.assertRaises(ValueError, projection.sanitized, self.raw, "0" * 64)
        for data in (self.raw[:-1], b" " + self.raw, self.raw.split(b"\n", 1)[1],
                     self.raw.replace(b'"block":0', b'"block":0,"block":0', 1)):
            self.assertRaises(ValueError, projection.sanitized, data, s.digest(data))
        for extra in ({"host": "redacted"}, {"samples": ["fictional-operand"]},
                      {"reason": "unapproved"}, {"wall_ns": 0.0}):
            self.assertRaises(ValueError, projection.project, extra)

    def test_changed_roles_and_clocks(self):
        for change in (dict(mode="http"), dict(position=True), dict(bracket_ns=1_000_000),
                       dict(advice=False), dict(before=[1] * 6), dict(rc=1), dict(policy=LEFT)):
            row = deepcopy(self.panel[0])
            row.update(change)
            raw = s.encoded(row) + self.raw.split(b"\n", 1)[1]
            self.assertRaises(ValueError, projection.sanitized, raw, s.digest(raw))

    def test_predecessor_sensitivity(self):
        # Twelve blocks have 24 equally weighted primary policy positions
        # per API and cache. The same-API predecessor need not be adjacent.
        for mode in fence.MODES:
            _, cold = fence.contexts(self.panel, mode, "cold")
            _, repeat = fence.contexts(self.panel, mode, "repeat")
            leaders = tuple(i for i, (x, _) in enumerate(cold) if x["lead"] == mode)
            self.assertEqual(fence.design(cold), (15, 3, [leaders], 0))
            self.assertEqual(fence.imbalance(cold, fence.BLOCKS, "predecessor"), 6)
            for row, repetitions in zip(cold, repeat, strict=True):
                for first, second in zip(row, repetitions, strict=True):
                    self.assertEqual(second["position"], first["position"] + 1)
                    self.assertEqual(second["last_session"], "none")
                    for key in ("predecessor", "same_predecessor", "prior_pair", "same_api"):
                        self.assertEqual(first[key], second[key])

        # Worst-case geometric bias at a fourfold predecessor spread is 2.
        clocks = [[{"q": 2}, {"q": 1}] for _ in fence.BLOCKS]
        stats, _ = fence.score(cold, clocks, fence.BLOCKS, ["q"])
        self.assertEqual(stats["prior_break_even"], "4.000000000")

    def test_reference_and_order(self):
        for change in (dict(typed_rows=77, id_rows=77), dict(reference="unverified"),
                       dict(case=s.CASES[1]), dict(status="timeout"), dict(wall_ns=0)):
            row = deepcopy(self.panel[0])
            row["samples"][0].update(change)
            self.assertRaises(ValueError, s.check_panel,
                              [row] + self.panel[1:])


if __name__ == "__main__":
    unittest.main()
