"""Run the complete scheduled v3 matrix in memory and corrupt receipts one dependency at a time."""
from copy import deepcopy
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import corpus
import corpus_extended as ext
import corpus_trial_tables as tables
import corpus_v3 as review
import corpus_v3_controls as v3
import corpus_v3_pack as pack
from corpus_pack import RESULTS, digest, encoded, parse
from test_corpus_extended import fixture, lines


def sign(ledger):
    files = ledger["files"]
    done = parse(files["complete.json"])
    done["digests"] = {k: digest(data.encode()) for k, data in files.items() if k != "complete.json"}
    files["complete.json"] = encoded(done).decode()


def event(arm, **fields):
    row = dict(v=1, strategy=arm, eligible=True, reason="eligible", rows=257, sources=4, targets=2, pairs=8,
               plus=True, inverse=False, predicate_known=True, events=8, seeks=8, edges=2, rounds=4, scheduler_ns=5,
               fallback=False, counts=0, probe_ns=15, peak_bytes=1024, pruned_edges=0, gap_hits=0, walk_hits=0,
               trace_omitted=False)
    row.update(fields)
    return row


class Experimental(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = RESULTS / "crj-corpus"
        cls.controls = ext.controls(cls.base)
        cls.observer = cls.controls[0][corpus.OBSERVER]
        cls.ref = v3.inputs(cls.observer)["checked-v2.json"]
        anchor = cls.base / "cohorts/audit-crjmain-crj1-ids.json.gz"
        cls.boot = ext.read_run(anchor, "audit-crjmain-crj1-ids")[0]["trial_boot_sha256"]

    def make(self, tag):
        data = fixture(tag, self.observer, self.ref, v3.contract, v3.TAGS)
        machine = v3.MACHINES[v3.machine(tag)]
        data["transfer_sha256"] = machine["transfer"].copy()
        data["boot_sha256"] = machine["boot"]
        data["trial_boot_sha256"] = machine["trial_boot"]
        manifest = parse(data["files"]["manifest.json"])
        manifest["boot_sha256"] = machine["trial_boot"]
        data["files"]["manifest.json"] = encoded(manifest).decode()
        # An all-failed single-case test has no per-mode clock. Give
        # each session a distinct duration to model independent ledgers.
        rows = pack.records(data["files"], "samples.jsonl")
        rows[0]["wall_ns"] += list(v3.TAGS).index(tag)
        data["files"]["samples.jsonl"] = lines(rows)
        sign(data)
        return data

    def test_plan_and_synthetic_replay(self):
        plan = review.plan(self.observer)
        self.assertEqual(encoded(plan), (self.base / "v3/plan.json").read_bytes())
        self.assertEqual((plan["scheduled_workers"], plan["scheduled_attempts"]), (346, 2180))
        self.assertEqual(v3.MACHINES["wd2"]["trial_boot"], self.boot)
        with TemporaryDirectory() as tmp, patch.object(ext, "controls", return_value=self.controls):
            folder = Path(tmp)
            (folder / "v3").mkdir()
            for area in ("cohorts", "worker-age", "extensions"):
                (folder / area).symlink_to(self.base / area)
            for tag in v3.WD2:
                (folder / "v3" / (tag + ".json.gz")).write_bytes(gzip.compress(encoded(self.make(tag))))
            result = review.report(folder)
            self.assertFalse(result["pending"])
            self.assertFalse(result["work_differences"])
            self.assertEqual(sum(row["pairs"] for family in result["interfaces"].values() for row in family.values()), 330)
            groups = result["campaigns"]
            self.assertEqual(len(groups), 10)
            self.assertEqual(sum(r["attempts"] for r in groups.values()), 660)
            self.assertEqual(sum(r["exposure"]["starts"] for r in groups.values()), 162)
            self.assertEqual(result["assigned_elsewhere"], list(v3.WD1))
            # Empty diagnostic logs never establish a prefix match.
            self.assertIn("dispatch", result["issues"])
            self.assertIsNone(groups["costs-crj467-price1-ids"]["pricing"]["comparisons"]["paired"]["profile"])
            self.assertEqual(groups["bridgeTime-crj467-domain3-http"]["arms"]["main"]["hdt_matches"], 0)
            bridge = groups["bridgeTime-crj467-domain3-http"]["pairs"]["main/extended"]
            self.assertEqual(bridge["restricted_wait"]["arms"]["control"]["wait_ns"], 720 * 10**9)
            self.assertEqual(bridge["restricted_wait"]["interval_ns"]["startup"], [0, 0])
            self.assertIn("memory_limit→memory_limit 4", "\n".join(tables.panels(
                "bridgeTime", groups["bridgeTime-crj467-domain3-http"])))
            late = next(iter(v3.WD1))
            (folder / "v3" / (late + ".json.gz")).write_bytes(gzip.compress(encoded(self.make(late))))
            with self.assertRaisesRegex(ValueError, "unexpected WD2"):
                review.report(folder)

    def test_late_timings_are_disjoint_and_require_a_different_boot(self):
        groups = {}
        for tag in v3.WD1:
            run = self.make(tag)
            validated = pack.validate(run, tag, self.observer)
            groups[tag] = review.summarize(run, validated, self.observer, self.ref["answers"], {})
            for changed in (dict(boot_sha256=self.observer["boot_sha256"]),
                            dict(trial_boot_sha256=self.boot), dict(transfer_sha256=v3.TRANSFER)):
                with self.assertRaisesRegex(ValueError, "v3 identity"):
                    pack.validate(run | changed, tag, self.observer)
        self.assertEqual(len(groups), 6)
        self.assertEqual(sum(r["attempts"] for r in groups.values()), 1520)
        self.assertEqual(sum(r["exposure"]["starts"] for r in groups.values()), 184)
        self.assertEqual(groups["pricedTime-crj467-price1-http"]["timing"]["control"], "meeting")
        price = groups["pricedTime-crj467-price1-http"]["pairs"]["meeting/union-meeting"]
        self.assertEqual(price["restricted_wait"]["horizon_ns"], 180 * 10**9)
        self.assertEqual(groups["extraTime-crj467-domain3-ids"]["timing"]["excluded"], ["c2rpqs/217"])
        pair = groups["extraTime-crj467-domain3-http"]["pairs"]["support-scalar/support-bits"]
        self.assertEqual(pair["timing"]["common"], list(ext.SUPPORT_KEYS))

    def test_manifest_control_and_extra_stream(self):
        tag = "labels-crj467-domain3-http"
        run = self.make(tag)
        self.assertEqual(len(pack.validate(run, tag, self.observer)[1]), 6)
        for path, value in [(("binaries", "main"), "f" * 64), (("policy_controls", "domain-bits", "factor"), None),
                            (("max_bytes",), 1 << 30), (("threads",), True), (("query_sha256", "c2rpqs/129"), "b" * 64)]:
            trial = deepcopy(run)
            meta = parse(trial["files"]["manifest.json"])
            sub = meta
            for k in path[:-1]:
                sub = sub[k]
            sub[path[-1]] = value
            trial["files"]["manifest.json"] = encoded(meta).decode()
            sign(trial)
            with self.assertRaises(ValueError):
                pack.validate(trial, tag, self.observer)
        run["files"]["bridge-0.jsonl"] = ""
        sign(run)
        with self.assertRaisesRegex(ValueError, "identity"):
            pack.validate(run, tag, self.observer)

    def test_slot_replacement_failure_counts_and_drift(self):
        tag = "pricedTime-crj467-price1-http"
        original = self.make(tag)
        for kind in ("slot", "typed", "count", "privacy", "dispatch"):
            trial = deepcopy(original)
            files = trial["files"]
            rows = pack.records(files, "samples.jsonl")
            last = rows[-1]
            if kind == "slot":
                rows[-1] = deepcopy(rows[0])
            elif kind == "typed":
                last["typed"][1] = "a" * 64
            elif kind == "privacy":
                last["query"] = "forbidden"
            elif kind == "count":
                done = parse(files["complete.json"])
                done["counts"]["ok"] -= 1
                files["complete.json"] = encoded(done).decode()
            else:
                last["batches"] = []
            files["samples.jsonl"] = lines(rows)
            sign(trial)
            with self.assertRaises(ValueError):
                pack.validate(trial, tag, self.observer)

    def test_cursor_and_producer_records(self):
        tag = "labels-crj467-domain3-http"
        trial = self.make(tag)
        files = trial["files"]
        entry = dict(strategy="bits", complete=True, rows=8, width=7, reserved=1024, subjects=4, groups=2,
                     pivots=2, emitted=4)
        files["domain-5.jsonl"] = lines([entry])
        sign(trial)
        with self.assertRaisesRegex(ValueError, "unbound"):
            pack.validate(trial, tag, self.observer)
        rows = pack.records(files, "samples.jsonl")
        rows[-1]["domain_stats"] = [entry]
        files["samples.jsonl"] = lines(rows)
        sign(trial)
        pack.validate(trial, tag, self.observer)
        entry["reserved"] = True
        files["domain-5.jsonl"] = lines([entry])
        files["samples.jsonl"] = lines(rows)
        sign(trial)
        with self.assertRaisesRegex(ValueError, "domain counters"):
            pack.validate(trial, tag, self.observer)
        record = dict(v=1, width=64, seeds=1, edges=3, lists=2, probes=1, output=1, complete=True)
        pack.stream("bridge", [record], v3.policy("extended"))
        with self.assertRaisesRegex(ValueError, "support counters"):
            pack.stream("bridge", [record], v3.policy("bridge-scalar"))

    def test_weighted_and_deferred_invariants(self):
        shared = dict(items=4, reused=4, seeks=4, edge_items=1, reused_edges=1)
        for arm, changes, bad in [
                ("weighted4-meeting", dict(**shared, alpha=4, dual=12, funded=4, rounds=6),
                 dict(alpha=16, dual=11, funded=5, items=5, seeks=5, rounds=9)),
                ("seal-paired", dict(**shared, rounds=2, sealed=1), dict(rounds=3, sealed=9, reused_edges=2)),
                ("defer-forward", dict(deferred=3, repaid=1, rounds=5), dict(rounds=6, repaid=2, deferred=2))]:
            settings = v3.policy(arm)
            row = event(arm, **changes)
            pack.work(row, arm, settings)
            for field, value in bad.items():
                with self.assertRaises(ValueError):
                    pack.work(dict(row, **{field: value}), arm, settings)

    def test_common_shape_and_profile_exclusions(self):
        keys = list(self.ref["answers"])[:2]
        batch = event("meeting")
        observed = {"observations": {k: [batch] for k in keys}}
        groups = {}
        for arm in v3.COSTS:
            b = dict(batch, strategy=arm, items=4, reused=4, edge_items=1, reused_edges=1)
            groups[arm] = [dict(id=k, status="ok", batches=[b]) for k in keys]
        groups["weighted4-paired"][0]["status"] = "timeout"
        groups["seal-meeting"][1]["batches"] = [dict(batch, strategy="seal-meeting", pairs=7)]
        data = review.costs.compare(groups, observed)
        self.assertEqual(data["excluded"]["weighted4-paired"], {keys[0]: "timeout"})
        self.assertEqual(data["excluded"]["seal-meeting"], {keys[1]: "shape"})
        for side, keep in (("paired", keys[1]), ("meeting", keys[0])):
            result = data["comparisons"][side]["profile"]
            self.assertEqual(list(result["events_items"]), [keep])
            self.assertEqual(result["at_price"]["4"]["best_fixed"], 24)

    def test_fallback_keeps_the_interrupted_round(self):
        arm = "domain-bits"
        row = event("meeting", reason="producer", events=3, fallback=True)
        pack.work(row, arm, v3.policy(arm))
        with self.assertRaisesRegex(ValueError, "fallback"):
            pack.work(row, "meeting", v3.policy("meeting"))
        with self.assertRaisesRegex(ValueError, "unfinished round"):
            pack.work(dict(row, fallback=False, reason="eligible"), arm, v3.policy(arm))


if __name__ == "__main__":
    unittest.main()
