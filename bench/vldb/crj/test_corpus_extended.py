"""Exercise all v2 protocol slots in memory and replay the two published producer telemetry suites."""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import corpus
import corpus_cohort_pack as panel
import corpus_controls as v2
import corpus_extended as ext
import corpus_interrupted as interrupted
import corpus_trial_tables as tables
from corpus_pack import RESULTS, digest, encoded, parse


def lines(rows):
    return "".join(json.dumps(r) + "\n" for r in rows)


def group(delta=False):
    row = dict(current_bytes=42, peak_bytes=42, anon_bytes=30, file_bytes=10)
    row.update({k + ("_delta" if delta else ""): 0 for k in panel.DELTAS})
    return row


def fixture(tag, observer, ref, contract=panel.contract, tags=v2.TAGS):
    # Synthetic attempts exercise the schedule and parser, never written
    # to the published campaign directory.
    keys, meta = contract(tag, observer)
    start = 2000000000 + list(tags).index(tag) * 10
    stamp = datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta.update(query_sha256={k: ref["query_sha256"][k] for k in keys}, timestamp=stamp, boot_sha256="a" * 64)
    rows, leaves, files = [], [], {"manifest.json": encoded(meta).decode()}
    statuses = {}
    mode = meta["mode"]
    for i, (block, arm) in enumerate(meta["schedule"]):
        if meta["diagnostics"]:
            files[f"events-{i}.jsonl"] = ""
            for stream in v2.streams(meta, arm):
                files[f"{stream}-{i}.jsonl"] = ""
        for k in keys:
            r = dict(block=block, worker=i, arm=arm, repeat=0, id=k, start=1, cgroup=group(True), wall_ns=999)
            n, h = ref["answers"][k]
            if k == "c2rpqs/217" or n > meta["max_rows"]:
                r.update(status="memory_limit" if k == "c2rpqs/217" else "timeout")
            else:
                r.update(status="ok", typed=[n, h], bytes=5000)
                r[mode + "_ns"] = 10 if arm in ("support-bits", "closed-components") else 20
                if mode == "ids":
                    r["id_rows"] = n
            if meta["diagnostics"]:
                r["batches"] = []
                for stream in v2.streams(meta, arm):
                    r[stream + "_stats"] = []
            statuses[r["status"]] = statuses.get(r["status"], 0) + 1
            rows.append(r)
        leaves.append(dict(start=1, mode=mode, worker_exit=-15, ready=group(), final=group(),
                           controls=meta["cgroup_v2"], reason="complete"))
    files.update({"samples.jsonl": lines(rows), "cgroups.jsonl": lines(leaves)})
    hashes = {k: digest(data.encode()) for k, data in files.items()}
    files["complete.json"] = encoded(dict(counts=statuses, digests=hashes)).decode()
    return dict(tag=tag, format="crj-cohort-v1", archive_sha256="f" * 64, files=files,
                utc_seconds=dict(started=start, receipt=start, complete=start + 5),
                transfer_sha256=dict(driver=v2.DRIVER, trial_script=v2.TRIAL_SCRIPT,
                                     sweep_script=v2.SWEEP_SCRIPT, **v2.INPUTS),
                trial_boot_sha256=meta["boot_sha256"], boot_sha256=observer["boot_sha256"])


class Extensions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.controls = corpus.load(RESULTS / "crj-corpus")
        cls.observer = cls.controls[0][corpus.OBSERVER]
        cls.inputs = v2.inputs(cls.observer)
        cls.ref = cls.inputs["checked-v2.json"]
        cls.tag = "answers-crj6-crj9-ids"

    def test_reconstruction_and_campaign_slots(self):
        self.assertEqual(len(self.ref["answers"]), 15)
        self.assertEqual(sum(a[0] for a in self.ref["answers"].values()), 733795)
        self.assertEqual(self.inputs["extra-v2.json"], sorted([*ext.SUPPORT_KEYS, *ext.CLOSED_KEYS, "c2rpqs/217"]))
        self.assertEqual({k: digest(encoded(v)) for k, v in self.inputs.items()}, v2.INPUTS)
        changed = deepcopy(self.observer)
        del changed["observations"][self.inputs["all-v2.json"][0]]
        with self.assertRaisesRegex(ValueError, "subgroup input drift"):
            v2.inputs(changed)

    def test_published_producer_meters(self):
        n = 0
        for p in (RESULTS / "crj-producers").glob("*-diagnostic/manifest.json"):
            m = parse(p.read_bytes())
            with gzip.open(p.parent / "samples.jsonl.gz") as raw:
                for row in map(parse, raw):
                    s = m["policy_controls"][row["arm"]]
                    for batch in row["batches"]:
                        panel.check_batch(batch, row["arm"], s)
                    for name in v2.streams(m, row["arm"]):
                        v2.stats(name, row[name + "_stats"], s)
                    n += 1
        self.assertEqual(n, 576)

    def test_private_transfer_order_and_bytes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, data in self.inputs.items():
                (root / name).write_bytes(encoded(data))
            fields = (v2.TRIAL_SCRIPT, v2.SWEEP_SCRIPT, v2.DRIVER, v2.INPUTS["all-v2.json"],
                      v2.INPUTS["checked-v2.json"], v2.INPUTS["extra-v2.json"])
            (root / "extended.ready").write_text(" ".join(fields) + "\n")
            v2.check_preparation(v2.preparation(root))
            for field in ("trial_script", "sweep_script", "driver"):
                with self.assertRaisesRegex(ValueError, "unbound v2 inputs"):
                    v2.check_preparation(v2.preparation(root) | {field: "1"*64})
            (root / "all-v2.json").write_text("[]\n")
            with self.assertRaisesRegex(ValueError, "changed subgroup inputs"):
                v2.preparation(root)

    def test_gates_are_separate_complete_and_consistent(self):
        main, candidate = ext.GATES
        original = ({main: "old"}, {main: "a"})
        for gates, hashes in (({main: 0}, {main: "a"}),
                              ({main: 0, candidate: 1}, {main: "changed", candidate: "b"})):
            with patch.object(corpus, "load", side_effect=[original, (gates, hashes)]):
                with self.assertRaises(ValueError):
                    ext.controls(Path("corpus"))
        gates = {main: "old", candidate: "new"}
        hashes = {main: "a", candidate: "b"}
        with patch.object(corpus, "load", side_effect=[original, (gates, hashes)]) as read:
            self.assertEqual(ext.controls(Path("corpus")), (gates, hashes))
            read.assert_called_with(Path("corpus/extensions/gates"))
        self.assertEqual(original, ({main: "old"}, {main: "a"}))

    def test_every_interface_and_policy_and_conditional_denominators(self):
        runs, receipts = deepcopy(self.controls)
        for i, (tag, role) in enumerate(ext.GATES.items()):
            gate = deepcopy(runs["gate-crjmain-both-base"])
            start = 1900000000 + 5 * i
            gate.update(tag=tag, utc_seconds=dict(started=start, receipt=start, complete=start + 3))
            gate["build"].update(source=v2.SOURCES[tag.split("-")[1]],
                                 workers={m: arms[role] for m, arms in v2.workers().items()})
            gate["evidence"]["inputs_sha256"]["samples.jsonl"] = digest(tag.encode())
            runs[tag], receipts[tag] = gate, digest(encoded(gate))
        gates = {tag: runs.pop(tag) for tag in ext.GATES}
        hashes = {tag: receipts.pop(tag) for tag in ext.GATES}
        loads = [(runs, receipts), (gates, hashes)]
        with TemporaryDirectory() as tmp, patch.object(corpus, "load", side_effect=loads):
            root = Path(tmp)
            folder = root / "extensions"
            folder.mkdir()
            for tag in v2.TAGS:
                packed = fixture(tag, self.observer, self.ref)
                (folder / (tag + ".json.gz")).write_bytes(gzip.compress(encoded(packed), mtime=0))
            result = ext.report(root)
        self.assertEqual(result["pending"], [])
        self.assertEqual(result["issues"], {})
        self.assertEqual(result["work_differences"], {})
        campaigns = result["campaigns"]
        self.assertEqual(sum(v["attempts"] for v in campaigns.values()), 850)
        rendered = tables.render(encoded(result)).decode()
        self.assertEqual(rendered.count("\n## "), len(v2.TAGS) + 1)
        self.assertIn("## Matching embedded and HTTP slots", rendered)
        self.assertIn("timeout→timeout 4", rendered)
        self.assertIn("| support-scalar/support-bits | 3 | 2.0000, 2.0000 | 2.000000–2.000000", rendered)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            tables.render(encoded(result | dict(pending=["timing"])))
        with self.assertRaisesRegex(ValueError, "missing jobs"):
            tables.render(encoded(result | dict(packs_sha256={})))
        for mode in ("ids", "http"):
            answer = campaigns[f"answers-crj6-crj9-{mode}"]
            self.assertEqual(answer["arms"]["auto"]["hdt_matches"], 14)
            self.assertEqual(answer["arms"]["auto"]["failures"]["c2rpqs/217"], {"memory_limit": 1})
            self.assertNotIn("timing", answer)
            timed = campaigns[f"timing-crj6-crj9-{mode}"]
            self.assertEqual(timed["timing"]["excluded"], ["c2rpqs/143", "c2rpqs/217"])
            self.assertEqual(timed["exposure"]["starts"], 16)
            self.assertEqual(timed["exposure"]["outside_attempts_ns"], 5*10**9 - 240*999)
            partition = timed["pairs"]["main/integrated"]["assigned_wall"]
            self.assertEqual(partition["by_status"]["timeout->timeout"]["n"], 4)
            self.assertEqual(partition["by_query"]["c2rpqs/217"]["ties"], 4)
            waits = timed["pairs"]["main/integrated"]["restricted_wait"]
            self.assertEqual(waits["horizon_ns"], 60 * 10**9)
            self.assertEqual(waits["by_status_ns"]["timeout->timeout"], 0)
            filtered = campaigns[f"filtered-crj6-crj9-{mode}"]
            self.assertNotIn("main", filtered["arms"])
            support = filtered["pairs"]["support-scalar/support-bits"]["timing"]
            self.assertEqual(set(support["common"]), set(ext.SUPPORT_KEYS))
            self.assertEqual(support["arms"]["support-bits"]["paired_geometric_mean_by_block"], [2, 2])
            closed = filtered["pairs"]["closed-domain/closed-components"]["timing"]
            self.assertEqual(closed["common"], list(ext.CLOSED_KEYS))

    def test_matched_interface_status_and_hash(self):
        a = dict(id="q", block=0, worker=0, arm="main", repeat=0, status="ok", typed=[9, "a"*64])
        b = dict(a, worker=1, status="timeout")
        inputs = {"timing": dict(ids=dict(main=[a, b]))}
        self.assertEqual(ext.exposure.matched_interfaces(inputs), {})
        inputs["timing"]["http"] = dict(main=[a, dict(b, status="memory_limit")])
        record = ext.exposure.matched_interfaces(inputs)["timing"]["main"]
        self.assertEqual((record["pairs"], record["same_typed"], record["matched_rows"]), (2, 1, 9))
        self.assertEqual(record["changes"], [dict(worker=1, id="q", transition="timeout->memory_limit")])
        for change in (dict(worker=2), dict(typed=[9, "b"*64])):
            inputs["timing"]["http"]["main"][0] = dict(a, **change)
            with self.assertRaises(ValueError):
                ext.exposure.matched_interfaces(inputs)

    def test_recovered_prefix_has_exact_files_and_remains_incomplete(self):
        top = RESULTS / "crj-corpus" / "extensions"
        record, _ = ext.read_run(top / "interrupted" / (interrupted.RECOVERY + ".json.gz"), interrupted.RECOVERY)
        previous, _ = ext.read_run(top / (interrupted.PREVIOUS + ".json.gz"), interrupted.PREVIOUS)
        result, _ = interrupted.validate(record, self.observer, previous)
        self.assertEqual((result["observed"], result["unknown_slots"]), (195, 45))
        self.assertEqual(sum(v["hdt_matches"] for v in result["arms"].values()), 129)
        self.assertEqual(sum(v["starts"] for v in result["arms"].values()), 19)
        record["files"]["complete.json"] = "{}"
        with self.assertRaisesRegex(ValueError, "recovery contents"):
            interrupted.validate(record, self.observer, previous)

    def test_recovery_session_gaps_and_mismatch_are_rejected(self):
        data = fixture(interrupted.JOB, self.observer, self.ref)["files"]
        meta = parse(data["manifest.json"])
        rows = [parse(s) for s in data["samples.jsonl"].splitlines()]
        leaves = [parse(s) for s in data["cgroups.jsonl"].splitlines()]
        refs = self.ref["answers"]
        for bad in (rows, rows[:14], [], rows[15:30], rows[:14] + [rows[0]]):
            with self.assertRaises(ValueError):
                interrupted.prefix(meta, bad, leaves, refs)
        for change in (dict(typed=[9,"b"*64]), dict(extra="private")):
            with self.assertRaises(ValueError):
                interrupted.prefix(meta, [rows[0] | change, *rows[1:15]], leaves[:1], refs)
        with self.assertRaises(ValueError):
            interrupted.prefix(meta, rows[:15], leaves[:2], refs)
        with self.assertRaisesRegex(ValueError, "failed answer validation"):
            v2.validate_references(dict(main=[dict(rows[0], status="invalid_answer")]), refs)

    def test_history_before_subset_selection_and_missing_io_are_preserved(self):
        a, b = [dict(worker=1, block=0, repeat=0, start=1, id=key, status="ok", wall_ns=250,
                     cgroup=dict(read_bytes_delta=0)) for key in ("x", "y")]
        first = [a, b]
        second = [dict(a, status="oversized_bytes", wall_ns=600),
                  dict(b, start=2, wall_ns=130, cgroup=dict(read_bytes_delta=None))]
        timed = ext.exposure.partition(first, second, ["y"])
        self.assertEqual(timed["delta_ns"], -120)
        self.assertEqual(timed["changed_history"]["y"][0]["control"], [1, 1, 2])
        self.assertEqual(timed["changed_history"]["y"][0]["treatment"], [1, 2, 1])
        self.assertEqual(ext.exposure.total(first, "read_bytes"), 0)
        self.assertIsNone(ext.exposure.total(second, "read_bytes"))
        full = ext.exposure.partition(first, second, ["x", "y"])
        self.assertEqual(full["delta_ns"], 230)
        self.assertEqual(full["by_status"]["ok->oversized_bytes"]["delta_ns"], 350)

    def test_launch_sensitivity_retains_a_whole_worker_for_both_queries(self):
        def arm(values):
            return [dict(id=k, block=w//2, worker=w, status="ok", ids_ns=n)
                    for w, pair in enumerate(values*2) for k, n in zip(("x", "y"), pair)]
        left = arm([(20, 80), (80, 20)])
        right = arm([(40, 40), (40, 40)])
        result = ext.exposure.sensitivity(left, right, ["x", "y"], "ids")
        for block in result:
            self.assertEqual(block["ratio_ppm"], 1_250_000)
            self.assertEqual([r["sign"] for r in block["launches"]], ["tied"]*4)
            self.assertEqual(block["omit_one_query"]["x"]["ratio_ppm"], 1_250_000)
        # Keeping one launch cannot be combined with a per-query choice of faster siblings.
        self.assertEqual(ext.exposure.sensitivity(left, right, ["x"], "ids")[0]["omit_one_query"], {})
        self.assertIsNone(ext.exposure.sensitivity(left, right, [], "ids"))
        with self.assertRaisesRegex(ValueError, "mirror pair"):
            ext.exposure.sensitivity(left[:-1], right, ["x", "y"], "ids")

    def test_empty_clock_intersection_keeps_every_transition_in_tables(self):
        def rows(status):
            return [dict(id="x", status=status, wall_ns=10, block=i//2, worker=i, start=1,
                         repeat=0, ids_ns=4) for i in range(4)]
        groups = dict(a=rows("timeout"), b=rows("ok"))
        p = ext.pair(groups, "a", "b", "ids", False, ["x"])
        self.assertEqual(list(tables.clocks(p)), [])
        self.assertEqual(next(tables.effects({"a/b": p}))[1:5], (0, "—", "—", "—"))
        self.assertIn("timeout→ok 4", next(tables.outcomes({"a/b": p}))[-1])

    def test_launch_cost_bounds_are_sharp_with_a_shared_budget(self):
        def arm(initial, state, last):
            return [dict(id=k, worker=0, start=s, wall_ns=w, status=t) for k, s, w, t in (
                ("first", 1, initial, "ok"), ("aborted", 1, 1, state), ("next", 2, last, "ok"))]
        left, right = arm(5, "timeout", 2), arm(3, "oversized_bytes", 4)
        keys = ["first", "aborted", "next"]
        for budget in range(6):
            result = ext.exposure.assigned_waits(left, right, keys, 5, budget)
            self.assertEqual(result["by_status_ns"]["timeout->oversized_bytes"], 0)
            for model in ("startup", "restart"):
                costs = []
                for p, q, r, s in product(range(budget+1), repeat=4):
                    if p+q+r+s <= budget and (model == "startup" or p+r == 0):
                        costs.append(min(3+r, 5) + min(4+s, 5) - min(5+p, 5) - min(2+q, 5))
                self.assertEqual(result["interval_ns"][model], [min(costs), max(costs)])
        subset = ext.exposure.assigned_waits(left, right, ["aborted", "next"], 5, 6)
        self.assertEqual(subset["arms"]["control"]["startup"]["recipients"], 1)
        self.assertEqual(subset["interval_ns"]["restart"], [-1, 3])

    def test_mismatch_cannot_hide_behind_agreeing_workers(self):
        run = fixture(self.tag, self.observer, self.ref)
        _, groups, _ = panel.validate(run, self.tag, self.observer)
        for rows in groups.values():
            next(r for r in rows if r["id"] == "c2rpqs/143")["typed"][1] = "0" * 64
        with self.assertRaisesRegex(ValueError, "independent typed"):
            v2.validate_references(groups, self.ref["answers"])

    def test_missing_telemetry_or_reference_is_rejected(self):
        run = fixture(self.tag, self.observer, self.ref)
        del run["files"]["closed-2.jsonl"]
        with self.assertRaisesRegex(ValueError, "cohort identity"):
            panel.validate(run, self.tag, self.observer)
        run = fixture(self.tag, self.observer, self.ref)
        run["transfer_sha256"]["checked-v2.json"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "unbound"):
            panel.validate(run, self.tag, self.observer)
        run = fixture(self.tag, self.observer, self.ref)
        m = parse(run["files"]["manifest.json"])
        m["query_sha256"]["c2rpqs/217"] = "0" * 64
        run["files"]["manifest.json"] = encoded(m).decode()
        with self.assertRaisesRegex(ValueError, "extended query hashes"):
            panel.validate(run, self.tag, self.observer)

    def test_private_telemetry_and_wrong_arm(self):
        good = dict(v=1, width=64, seeds=10, edges=5, lists=12, probes=4, output=0, complete=True)
        v2.stats("support", [good], v2.policy("integrated"))
        for alteration in (dict(private="never public"), dict(complete=1), dict(width=1)):
            with self.assertRaisesRegex(ValueError, "support counters"):
                v2.stats("support", [good | alteration], v2.policy("integrated"))
        fallback = dict(v=1, strategy="closed-domain", rows=0, elapsed_ns=1, links=2, prefixes=0, fallback=True)
        v2.stats("closed", [fallback], v2.policy("closed-domain"))
        with self.assertRaisesRegex(ValueError, "closed counters"):
            v2.stats("closed", [fallback | {"fallback": False}], v2.policy("closed-domain"))
        with self.assertRaisesRegex(ValueError, "closed counters"):
            v2.stats("closed", [fallback], v2.policy("integrated"))

    def test_normalization_keeps_counts_and_raw_receipt(self):
        batch = dict(events=33, edges=17, scheduler_ns=18, probe_ns=21, peak_bytes=64)
        original = dict(batches=[batch], support_stats=[], closed_stats=[dict(rows=5, elapsed_ns=7)])
        self.assertEqual(ext.normalized(original), dict(batches=[dict(events=33, edges=17)], closed_stats=[dict(rows=5)]))
        self.assertEqual(original["batches"][0]["scheduler_ns"], 18)


if __name__ == "__main__":
    unittest.main()
