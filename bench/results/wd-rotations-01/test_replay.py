"""Small deterministic adversarial panel. All numeric fixtures here are fabricated."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lx_report import comparison_stats, distribution, summarize
from lx_schema import (CASES, CONTROLS, EVENTS, MODES, POLICIES, SNAP, check_panel, digest,
                       encoded, sessions)
from replay import replay
from lx_table import render


def fake_worker(mode, reason="complete", index=1):
    snap = {k: 0 for k in SNAP | EVENTS}
    snap.update(read_bytes=None, peak_bytes=123)
    return dict(mode=mode, reason=reason, start=index, worker_exit=-15, controls=CONTROLS.copy(),
                ready=snap.copy(), final=snap.copy())


def fake_row(q, i, n, mode):
    cg = {k: 0 for k in SNAP}
    cg.update({k + "_delta": 0 for k in EVENTS})
    cg.update(peak_bytes=123, read_bytes_delta=None)
    result = dict(case=q, mode=mode, status="ok", start=1, wall_ns=n+1, bytes=456,
                  cgroup=cg, reference="match", typed_rows=i)
    result[mode + "_ns"] = n
    if mode == "ids":
        result["id_rows"] = i
    return result


def fake_panel():
    result = []
    for block in range(7):
        for assignment in sessions(block):
            mode = assignment["mode"]
            cold = assignment["cache"] == "cold"
            n = (100 + block) * (5 if mode == "http" else 1) * (1 if cold else 2)
            if assignment["policy"] == "meeting":
                n *= 2
            samples = [fake_row(q, i, n, mode) for i, q in enumerate(CASES)]
            peer = {}
            if not cold:
                peer["cold"] = ["agree"] * 10
            if mode == "http":
                peer["ids"] = ["agree"] * 10
            result.append(dict(assignment, advice=cold, elapsed_ns=(block + 1) * 10**9,
                               utc_span_s=block + 1, before=[0 if cold else 1] * 6, after=[1] * 6,
                               gap_ns=7 if assignment["position"] else None, before_ns=1, after_ns=2,
                               rc=0, workers=[fake_worker(mode)], samples=samples, peer=peer))
    return result


def challenge():
    panel = fake_panel()
    # Engine timeout is complete as a transport response. No worker restart.
    s = panel[0]
    r = s["samples"][5]
    for k in ("bytes", "typed_rows", "id_rows"):
        del r[k]
    r.update(status="timeout", reference="incomplete")
    # A fast but incorrect complete answer is excluded from verified metrics.
    r = s["samples"][4]
    r.update(ids_ns=0, reference="mismatch")
    s["rc"] = 1
    # Aborted exchange, worker restart and extra session wall.
    r = s["samples"][6]
    for k in ("bytes", "typed_rows", "id_rows", "ids_ns"):
        del r[k]
    r.update(status="client_timeout", reference="incomplete", aborted=True, worker_exit=None)
    s["workers"][0]["reason"] = "client_timeout"
    s["workers"].append(fake_worker("ids", index=2))
    for r in s["samples"][7:]:
        r["start"] = 2
    s.update(elapsed_ns=3 * 10**9, utc_span_s=3)
    for s in panel:
        if s["block"] == 0 and s["policy"] == "baseline":
            for key in s["peer"]:
                if (key, s["cache"], s["mode"]) in (("ids", "cold", "http"), ("cold", "repeat", "ids")):
                    s["peer"][key][4:7] = ["mismatch", "incomplete", "incomplete"]
    return panel


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = challenge()
        cls.score = summarize(cls.panel)

    def test_counts_and_denominators(self):
        s = self.score
        self.assertEqual((s["sessions"], s["attempted"], s["verified"]), (196, 1960, 1957))
        cell = s["strata"]["ids.cold"]
        self.assertEqual(cell["common_cases"], list(CASES[:4] + CASES[7:]))
        a = cell["arms"]["baseline"]
        self.assertEqual((a["verified"], a["restarts"], a["elapsed_ns"]), (67, 1, 30 * 10**9))
        self.assertEqual(a["verified_qps"], "2.233333333")
        self.assertEqual(a["by_block"][0]["verified_qps"], "2.333333333")
        self.assertEqual(a["verified_primary"]["zero"], 0)
        self.assertEqual(a["status_ok_primary"]["zero"], 1)
        self.assertEqual(a["common_primary"]["n"], 49)
        self.assertEqual(s["strata"]["http.cold"]["common_cases"], list(CASES))
        self.assertEqual(s["strata"]["ids.repeat"]["arms"]["baseline"]["common_primary"]["p50_ns"], 206)
        self.assertEqual(s["ids_vs_http"]["cold"]["baseline"]["typed_pairs"],
                         {"agree": 67, "incomplete": 2, "mismatch": 1})
        self.assertEqual(s["cold_vs_repeat"]["ids"]["baseline"]["right_only"], 3)

    def test_statistics(self):
        s = self.score["strata"]["ids.cold"]["paired"]["meeting_vs_heuristic"]
        self.assertEqual((s["wins"], s["ties"], s["losses"]), (0, 0, 7))
        self.assertEqual(len(s["individual_gt_1_5x"]), 70)
        self.assertEqual(s["by_block"][0]["control_ns"], 700)
        self.assertEqual(s["seven_block_speedups"]["geometric_mean"], "0.500000000")
        self.assertEqual(s["seven_block_speedups"]["leave_one_block_out_median"]["low"], "0.500000000")
        ranks = distribution(range(1, 71))
        self.assertEqual([ranks[f"p{k}_ns"] for k in (50, 95, 99)], [35, 67, 70])
        self.assertIsNone(comparison_stats([1] * 6 + [0]))

    def test_block_sensitivity(self):
        panel = fake_panel()
        for s in panel:
            if (s["policy"], s["mode"], s["cache"]) == ("forward", "ids", "cold"):
                for r in s["samples"]:
                    n = r["ids_ns"] * (32 if s["block"] == 6 else 1)
                    n = n if s["block"] == 6 else n // 2
                    r.update(ids_ns=n, wall_ns=n+1)
        result = summarize(panel)["strata"]["ids.cold"]["paired"]["forward_vs_baseline"]
        # Six wins and one large loss produce a favorable geometric mean,
        # yet total candidate time is larger. Never substitute a pooled ratio.
        blocks = result["by_block"]
        self.assertGreater(sum(r["candidate_ns"] for r in blocks), sum(r["control_ns"] for r in blocks))
        stats = result["seven_block_speedups"]
        self.assertGreater(float(stats["geometric_mean"]), 1)
        self.assertAlmostEqual(float(stats["leave_one_block_out_geometric_mean"]["high"]),
                               (2**3 * 101/50 * 103/51 * 105/52)**(1/6), places=8)
        self.assertEqual(result["losses"], 1)

    def test_absent_cohort(self):
        panel = fake_panel()
        for r in panel[0]["samples"]:
            r["reference"] = "mismatch"
        panel[0]["rc"] = 1
        panel[1]["peer"]["cold"] = ["mismatch"] * 10
        for s in panel:
            if (s["block"], s["policy"], s["mode"], s["cache"]) == (0, "baseline", "http", "cold"):
                s["peer"]["ids"] = ["mismatch"] * 10
        cell = summarize(panel)["strata"]["ids.cold"]
        self.assertEqual(cell["common_cases"], [])
        pair = cell["paired"]["forward_vs_baseline"]
        self.assertIsNone(pair["seven_block_speedups"])
        self.assertEqual([pair[k] for k in ("wins", "losses", "ties")], [0, 0, 0])

    def test_rotation(self):
        for mode in MODES:
            for p in POLICIES:
                group = [s for s in self.panel if s["policy"] == p and s["mode"] == mode
                         and s["cache"] == "cold"]
                self.assertEqual(sorted(s["slot"] for s in group), list(range(7)))
        expected = ("baseline-ids meeting-http forward-ids heuristic-http heuristic-ids forward-http "
                    "meeting-ids baseline-http reverse-ids independent-http paired-ids paired-http "
                    "independent-ids reverse-http")
        self.assertEqual(" ".join(f"{s['policy']}-{s['mode']}" for s in self.panel[:28:2]), expected)
        self.assertEqual(self.panel[28]["mode"], "http")
        self.assertEqual(self.panel[28]["policy"], "reverse")

    def test_adversaries(self):
        def mutate(which):
            first = deepcopy(self.panel[0])
            a = first["samples"][0]
            if which == "eviction":
                first["before"][0] = 1
            elif which == "cross-clock":
                a["http_ns"] = 1
            elif which == "worker":
                first["samples"][7]["start"] = 1
            elif which == "boolean":
                a["wall_ns"] = True
            elif which == "trace":
                a["trace"] = {}
            elif which == "peer":
                first["peer"]["ids"] = ["agree"] * 10
            elif which == "cap":
                a["bytes"] = (1 << 29) + 1
            elif which == "digest":
                a["typed"] = [0, "a" * 64]
            elif which == "wrong_rc":
                first["rc"] = 0
            elif which == "bracket":
                first["elapsed_ns"] = 1
            elif which == "reordered":
                first["samples"].reverse()
            elif which == "clock":
                a["ids_ns"] = a["wall_ns"] + 1
            return [first, *self.panel[1:]]
        for name in ("eviction", "cross-clock", "worker", "boolean", "trace", "peer", "cap",
                     "digest", "wrong_rc", "bracket", "reordered", "clock"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                check_panel(mutate(name))
        with self.assertRaises(ValueError):
            check_panel(self.panel[:-1])

    def test_tables(self):
        text = render(self.score)
        self.assertIn("Correctness gate failed", text)
        self.assertIn("1957 of 1960", text)
        self.assertEqual(text.count("| meeting vs heuristic |"), 4)
        self.assertEqual(text.count("| cold / repeat |"), 14)
        self.assertIn("| baseline | 67 | 2 | 1 | 2.233 |", text)

    def test_projection_pin(self):
        raw = b"".join(map(encoded, self.panel))
        self.assertEqual(replay(raw, digest(raw)), encoded(self.score))
        with self.assertRaises(ValueError):
            replay(raw.rstrip(), digest(raw))
        duplicate = raw.replace(b'{"advice":', b'{"advice":true,"advice":', 1)
        with self.assertRaises(ValueError):
            replay(duplicate, digest(duplicate))


if __name__ == "__main__":
    unittest.main()
