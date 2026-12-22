"""Exercise matched comparator boundaries before opening the local graph."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factor_compressed_cases import WITH_DEFER
from factor_compressed_receipts import replay
from factor_compressed_trials import MODES, order
from factor_defer_verified import REVISION, assignment, comparison, direct_source, group, score
from factor_scope import digest
from test_factor_compressed_verified import jobs, row
from test_factor_defer import delayed
from test_factor_source import direct

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-defer-verified"


def fixture(arm):
    mode, policy = arm.split("/")
    result = row(f"joined/{policy}" if mode == "defer" else arm)
    if mode == "direct":
        result["logical"] = direct(policy, 1)["logical"]
        if policy == "scalar":
            result["selection"] = "direct"
    elif mode == "defer":
        result["logical"] = delayed(policy)["logical"]
    return result


class Matched(unittest.TestCase):
    def test_rotations(self):
        items = list(jobs())
        frozen = assignment(items)
        self.assertEqual(frozen["worker"], REVISION)
        self.assertEqual(frozen["attempts"], 752)
        assignments = list(order(items, WITH_DEFER))
        self.assertEqual(len(set(assignments)), 752)
        for job in items:
            self.assertEqual(Counter(mode for _, mode, j in assignments if j == job), Counter(WITH_DEFER))
        for i, control in enumerate(WITH_DEFER):
            batch = [mode for r, mode, _ in assignments if r == i]
            self.assertEqual(batch[0], control)
            self.assertEqual(len(batch), 48 if i < 15 else 32)

    def test_all_three_comparators_and_missing_rows(self):
        job = list(jobs())[-1]
        controls = {(job, mode): fixture(mode) for mode in WITH_DEFER}
        old = {(job.query, mode): deepcopy(controls[job, mode]) for mode in MODES}
        reference = {job.query: dict(status="ok", count=4)}
        result = group([job], controls, reference, old)
        self.assertEqual(result["agreement"], {"unanimous": 1})
        self.assertEqual(result["delayed"]["packed"]["outcomes"], {"checked": 1})
        self.assertEqual(result["delayed"]["packed"]["ratio_millionths"]["maximum"], 1_166_667)
        self.assertEqual(result["delayed"]["packed"]["scalar_probes"],
                         dict(direct=6, joined=10, defer=7, fixed=6))
        self.assertEqual(result["modes"]["direct/packed"]["independent"], {"match": 1})
        self.assertEqual(result["prior"]["joined/packed"], {"identical": 1})
        controls[job, "defer/packed"] = dict(status="space")
        partial = group([job], controls, reference, old)
        self.assertEqual(partial["agreement"], {"partial_agreement": 1})
        controls[job, "joined/auto"]["number"] = 3
        next_result = group([job], controls, reference, old)
        self.assertEqual(next_result["agreement"], {"disagreement": 1})
        self.assertEqual(next_result["delayed"]["packed"]["ratio_millionths"], {"n": 0})
        self.assertEqual(next_result["delayed"]["packed"]["outcomes"], {"incomplete": 1})
        self.assertEqual(next_result["delayed"]["auto"]["outcomes"], {"disagreement": 1})
        self.assertEqual(next_result["modes"]["joined/auto"]["independent"], {"mismatch": 1})
        self.assertEqual(next_result["modes"]["defer/packed"]["independent"], {"worker_space": 1})
        self.assertEqual(score(fixture("joined/auto"), dict(status="timeout")), "reference_timeout")

    def test_source_decision_and_bound_replay(self):
        controls = {mode: fixture(f"{mode}/packed") for mode in ("direct", "joined", "defer")}
        self.assertEqual(comparison(controls), "checked")
        for field in ("live", "counts", "seeks", "deferred_misses", "initial_reads", "base_probes"):
            changed = deepcopy(controls)
            changed["defer"]["logical"][field] += 1
            with self.assertRaises(ValueError, msg=field):
                comparison(changed)
        for source in ("scalar", "auto", "packed"):
            direct_source(fixture("direct/cursor"), fixture(f"direct/{source}"))
        bad = fixture("direct/scalar")
        bad["logical"]["counts"] += 1
        with self.assertRaises(ValueError):
            direct_source(fixture("direct/cursor"), bad)
        controls["defer"]["selection"] = "declined"
        self.assertEqual(comparison(controls), "different_source")

    def test_failed_head_admission_survives_interrupted_shutdown(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            job = next(jobs())
            mode = "defer/packed"
            packet = dict(query=digest(job.query), mode=mode, reply=dict(status="client_timeout", aborted=True),
                          shutdown="aborted", body=None, samples=[])
            (folder / "decisions").touch()
            (folder / "trace").write_text(
                "plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=22 descriptor_bytes=96 "
                "heads_bytes=0 heads_refused=1 components=1 exceptions=1 seeks=4 counts=8 repeated=1 "
                "corrections=1 races=1 abandoned=2 intersections=0 meetings=0 last_candidates=0 "
                "unions=0 sources=0 aliases=0 joined=0 live=0 base_probes=0 credits=0 point_reads=0 "
                "point_hits=0 initial_reads=0 deferred_misses=0 root_requests=0 root_lists=0 "
                "root_declines=0 root_keys=0 outcome=accepted\n")
            result = replay(folder, packet, mode, job)
            self.assertEqual(result["selection"], "heads_refused")
            self.assertEqual(result["fallback"]["counts"], 8)
            self.assertNotIn("logical", result)

    def test_locked_assignment(self):
        raw = (FOLDER / "schedule.json").read_bytes()
        self.assertEqual(digest(raw), "7072010f6b15af8c9c582c2bd63dd116d3e0fdfe16db751ba64e7fd59ac836f4")
        freeze = json.loads(raw)
        self.assertEqual(freeze["controls"], list(WITH_DEFER))
        self.assertEqual(freeze["worker"], REVISION)

    def test_all_sixteen_arms_and_historical_tiers(self):
        raw = (FOLDER / "report.json").read_bytes()
        self.assertEqual(digest(raw), "b42a73c9ffc38bfc01396cd833545c1ec68f1d5ca10bec9d3d027790cd7c7190")
        panel = json.loads(raw)
        self.assertEqual(panel["frozen"], json.loads((FOLDER / "schedule.json").read_bytes()))
        groups = panel["groups"]
        self.assertEqual({k: v["assigned"] for k, v in groups.items()},
                         {"typed": 26, "blank": 3, "native": 11, "open": 7})
        self.assertEqual(set(panel["all"]["modes"]), set(WITH_DEFER))
        self.assertEqual(set(panel["all"]["prior"]), set(MODES))
        for mode, entry in panel["all"]["modes"].items():
            parts = [g["modes"][mode] for g in groups.values()]
            self.assertEqual(sum(p["attempts"] for p in parts), 47)
            for field in ("logical", "budget", "projection", "selections", "independent", "outcomes", "shutdown"):
                total = Counter()
                for part in parts:
                    total.update(part[field])
                self.assertEqual(dict(total), entry[field])
            self.assertEqual(sum(p["samples"] for p in parts), entry["samples"])
            self.assertEqual(sum(p["lost_samples"] for p in parts), entry["lost_samples"])
        for policy, entry in panel["all"]["delayed"].items():
            parts = [g["delayed"][policy] for g in groups.values()]
            for field in ("outcomes", "scalar_probes", "comparison"):
                total = Counter()
                for part in parts:
                    total.update(part[field])
                self.assertEqual(dict(total), entry[field])
            self.assertEqual(sum(entry["outcomes"].values()), 47)
            ratios = entry["ratio_millionths"]
            self.assertEqual(ratios["n"], sum(entry["outcomes"].get(k, 0) for k in ("checked", "empty")))
            if ratios["n"]:
                self.assertLessEqual(ratios["maximum"], 1_500_000)
