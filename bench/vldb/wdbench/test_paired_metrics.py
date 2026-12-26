"""Tiny in-memory answers with the public gate manifest, no worker or database."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import paired_metrics as metrics
from audit_pack import SUPPORT, encoded, ordered, parse
from dispatch import COUNTERS
from prepare import digest, manifest
import run

GATE = Path(__file__).resolve().parents[2] / "results/hdt-mirror-v1/reference.json"
BOOT = "77f42517-04bb-4368-bdf7-354f05a57752"
SHA = digest(b"test worker")
CONTROLS = {"memory.max": 32 << 20, "memory.swap.max": 0, "memory.oom.group": 1}


def write(root, name, data):
    if name.endswith(".jsonl"):
        raw = b"".join(json.dumps(line).encode() + b"\n" for line in data)
    else:
        raw = encoded(data)
    (root / name).write_bytes(raw)


def fixture(root, labels, modes=("ids",), *, diagnostic=False, cg=False, clock=10, **override):
    root.mkdir()
    source = parse(GATE.read_bytes())
    header = {k: source[k] for k in ("source_commit", "source_sha256", "suite", "query_sha256")}
    meta = dict(header, **run.graph(False), expected_triples=run.TRIPLES, manifest_sha256=SHA, boot=BOOT,
                system="Linux", kernel="test", rayon_num_threads="1", cache_mib=4, memory_mib=8,
                timeout_s=1, grace_s=2, max_rows=100_000, max_bytes=32 << 20, stats=False,
                graph_check="cardinality only", binaries=dict.fromkeys(modes, SHA), reference_sha256=SHA,
                reference_variant="derived-55-v1", cross_variant=False)
    if diagnostic:
        meta.update(crj="meeting", dispatch_log=True)
    if cg:
        meta.update(cgroup_v2=CONTROLS)
    meta.update(override)
    write(root, "receipt.json", meta)
    selected = ordered("full" if meta["suite"] == "subset" else meta["suite"])
    selected = [case for case in selected if case.key in meta["query_sha256"]]
    rows, leaves, records = [], [], {m: {} for m in modes}
    for mode in modes:
        start = 1
        for case, label in zip(selected, labels):
            r = dict(case=case.key, mode=mode, start=start, wall_ns=100, status=label, reference="incomplete")
            if label in ("match", "mismatch", "unverified"):
                r.update(status="ok", reference=label, typed=[2, SHA if label != "mismatch" else digest(b"wrong")],
                         bytes=128)
                r[mode + "_ns"] = clock
                if mode == "ids":
                    r.update(id_rows=2)
            if label in ("client_timeout", "worker_oom", "transport_error"):
                r.update(aborted=True)
                start += 1
            if mode == "ids" and "http" in records:
                r.update(cross_mode=run.agreement(r, records["http"][case.key]))
            if cg:
                r.update(cgroup=dict(peak_bytes=55, current_bytes=10, file_bytes=4, anon_bytes=6))
                if r.get("aborted") or len(records[mode]) == len(labels) - 1:
                    final = dict(peak_bytes=60, max_events=1, oom=int(label == "worker_oom"),
                                 oom_kill=int(label == "worker_oom"), pgmajfault=3, read_bytes=None)
                    leaves.append(dict(mode=mode, start=r["start"], controls=CONTROLS, final=final,
                                       reason=label if r.get("aborted") else "complete"))
            rows.append(r)
            records[mode][case.key] = r
    write(root, "samples.jsonl", rows)
    write(root, "coverage.json", run.coverage(selected, records))
    if cg:
        write(root, "cgroups.jsonl", leaves)
    if meta["suite"] == "subset":
        bound = {path.name: digest(path.read_bytes()) for path in root.iterdir()}
        write(root, "summary.json", dict(
            inputs_sha256=bound, phase=meta["phase"], format=meta["format"], panel=meta["panel"],
            requested_anchor=meta["requested_anchor"], requested_crj=meta.get("crj"),
            requested_physical=meta.get("physical"), assigned_per_mode=len(selected),
            all_attempted=len(rows) == len(selected) * len(modes)))
    if diagnostic:
        event = dict(dict.fromkeys(COUNTERS, 0), v=1, strategy="meeting", reason="capacity",
                     edges=17, seeks=5, probe_ns=8, fallback=True, eligible=True, inverse=False, plus=False)
        write(root, "crj.jsonl", [dict(id=r["case"], batches=[event] if i == 0 else []) for i, r in enumerate(rows)])
        write(root, "crj-checksums.json",
              {name: digest((root / name).read_bytes()) for name in ("receipt.json", "samples.jsonl", "crj.jsonl")})
    return root


class PairedMetrics(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_preserves_failures_unattempted_and_unverified(self):
        a = fixture(self.root / "a", ["match", "unverified", "match", "memory_limit", "timeout", "client_timeout"])
        b = fixture(self.root / "b", ["match", "unverified", "mismatch", "oversized_rows", "match"], clock=5)
        result = metrics.analyze([("a", a), ("b", b)])
        arm = result["runs"]["a/ids"]["groups"]["all"]
        self.assertEqual((arm["selected"], arm["attempted"], arm["correct"], arm["failed_attempts"]), (30, 6, 2, 3))
        self.assertEqual(arm["outcomes"]["unattempted"], 24)
        self.assertEqual(arm["funnel"]["timeout"], 2)
        self.assertEqual(arm["attempted_per_wall_s"], 1e7)
        self.assertEqual(arm["correct_per_wall_s"], 2e9 / 600)
        self.assertEqual(arm["censoring"]["censored"], 2)
        self.assertIsNone(arm["censoring"]["upper_wall_ns"]["p95"])
        self.assertEqual(arm["censoring"]["upper_wall_ns"]["p50"], 100)
        pair = result["pairs"][0]["groups"]["all"]
        self.assertEqual(pair["transitions"]["memory_limit"]["oversized_rows"], 1)
        self.assertEqual(pair["transitions"]["client_timeout"]["unattempted"], 1)
        self.assertEqual(pair["funnel_transitions"]["timeout"]["verified_match"], 1)
        self.assertEqual(pair["equal_typed"]["n"], 2)
        self.assertEqual(pair["equal_verified"]["n"], 1)
        self.assertEqual(pair["equal_verified"]["left_over_right"]["p95"], 2)
        self.assertEqual(pair["typed_disagreements"], [ordered("gate")[2].key])

    def test_both_interfaces_and_distinct_clocks(self):
        both = fixture(self.root / "both", ["match"] * 30, ("http", "ids"))
        ids = fixture(self.root / "ids", ["match"] * 30)
        http = fixture(self.root / "http", ["match"] * 30, ("http",))
        output = self.root / "out.json"
        metrics.main([str(output), "--run", "a", str(both), "--run", "b", str(ids), "--run", "b", str(http)])
        data = parse(output.read_bytes())
        self.assertNotIn(BOOT, output.read_text())
        self.assertEqual(len(data["pairs"]), 4)
        for pair in data["pairs"]:
            same_worker = pair["left"].split("/")[1] == pair["right"].split("/")[1]
            self.assertEqual("left_over_right" in pair["groups"]["all"]["equal_verified"], same_worker)
            self.assertEqual(pair["groups"]["paths"]["equal_verified"]["n"], 6)

    def test_cgroup_peaks_are_never_summed_and_missing_counters_are_unknown(self):
        a = fixture(self.root / "a", ["worker_oom", "match", "memory_limit"], cg=True)
        b = fixture(self.root / "b", ["match"], cg=True)
        rows = metrics.analyze([("a", a), ("b", b)])["runs"]["a/ids"]
        self.assertEqual(rows["memory"]["max_worker_peak_bytes"], 60)
        self.assertEqual(rows["memory"]["lifetime"]["oom_kill"]["total"], 1)
        self.assertIsNone(rows["memory"]["lifetime"]["read_bytes"]["total"])
        self.assertEqual(rows["groups"]["all"]["funnel"]["oom"], 1)

    def test_unbound_or_mixed_diagnostics_rejected(self):
        a = fixture(self.root / "a", ["match", "memory_limit"], crj="meeting", dispatch_log=False)
        b = fixture(self.root / "b", ["match"])
        d = fixture(self.root / "d", ["match", "timeout"], diagnostic=True, clock=99)
        paths = [("a", a), ("b", b)]
        rows = metrics.analyze(paths, [("a", d)])["runs"]["a/ids"]
        self.assertEqual(rows["groups"]["all"]["typed"]["clock_ns"]["total"], 10)
        log = rows["diagnostic"]["crj"]
        self.assertEqual((log["attempted"], log["with_batches"], log["fallback"]), (2, 1, 1))
        self.assertEqual(log["counters"]["edges"]["total"], 17)
        self.assertEqual(log["counters"]["probe_ns"]["total"], 8)
        self.assertNotIn("probes", log["counters"])
        with self.assertRaises(ValueError):
            metrics.analyze([("a", a), ("d", d)])
        write(d, "crj.jsonl", [])
        with self.assertRaisesRegex(ValueError, "unbound dispatch"):
            metrics.analyze(paths, [("a", d)])

    def test_same_boot_limits_manifest_and_reference_required(self):
        a = fixture(self.root / "a", ["match"])
        b = fixture(self.root / "b", ["match"])
        meta = parse((b / "receipt.json").read_bytes())
        for key, value in (("boot", BOOT.replace("77f", "87f")), ("timeout_s", 2), ("memory_mib", 16),
                           ("reference_sha256", "1" * 64), ("manifest_sha256", "2" * 64), ("query_sha256", {})):
            write(b, "receipt.json", {**meta, key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                metrics.analyze([("a", a), ("b", b)])

    def test_incompatible_isolated_blank_counts_exclude_an_unverified_answer_pair(self):
        paths = [(arm, fixture(self.root / arm, ["unverified"], blank_node_check=run.ISOLATED_BNODES))
                 for arm in ("A", "P")]
        root = paths[1][1]
        row = parse((root / "samples.jsonl").read_bytes())
        write(root, "samples.jsonl", [dict(row, blank_nodes=1)])
        comparison = metrics.analyze(paths)["pairs"][0]["groups"]["all"]
        self.assertEqual(comparison["typed_disagreements"], [row["case"]])
        self.assertEqual(comparison["equal_typed"]["n"], 0)
        for bad in (0, True, -1, 3):
            write(root, "samples.jsonl", [dict(row, blank_nodes=bad)])
            with self.assertRaisesRegex(ValueError, "blank"):
                metrics.analyze(paths)

    def test_blank_counts_require_a_complete_isolated_answer(self):
        for label in ("unverified", "memory_limit"):
            fields = {} if label == "unverified" else {"blank_node_check": run.ISOLATED_BNODES}
            a = fixture(self.root / label, [label], **fields)
            row = parse((a / "samples.jsonl").read_bytes())
            write(a, "samples.jsonl", [dict(row, blank_nodes=1)])
            with self.assertRaisesRegex(ValueError, "blank"):
                list(metrics.load(a))

    def test_invalid_completion_clocks_duplicate_attempts_and_false_coverage(self):
        a = fixture(self.root / "a", ["match"])
        b = fixture(self.root / "b", ["match"])
        row = parse((b / "samples.jsonl").read_bytes())
        for invalid in ([row, row], [dict(row, ids_ns=True)], [dict(row, ids_ns=101)], [dict(row, id_rows=0)], []):
            write(b, "samples.jsonl", invalid)
            with self.assertRaises(ValueError):
                metrics.analyze([("a", a), ("b", b)])

    def test_unreferenced_isolated_runs_only_pair_under_the_same_protocol(self):
        paths = []
        for label in ("a", "b"):
            root = fixture(self.root / label, ["unverified"], blank_node_check=run.ISOLATED_BNODES)
            meta = parse((root / "receipt.json").read_bytes())
            for field in ("reference_sha256", "reference_variant", "cross_variant"):
                del meta[field]
            write(root, "receipt.json", meta)
            paths.append((label, root))
        result = metrics.analyze(paths)
        self.assertIsNone(result["protocol"]["reference_sha256"])
        self.assertEqual(result["pairs"][0]["groups"]["all"]["equal_verified"]["n"], 0)
        self.assertEqual(result["pairs"][0]["groups"]["all"]["equal_typed"]["n"], 1)
        del meta["blank_node_check"]
        write(root, "receipt.json", meta)
        with self.assertRaises(ValueError):
            metrics.analyze(paths)

    def test_interleaved_interfaces_preserve_baseline_direction_and_policy_changes(self):
        controls = dict(physical=dict(chain="masked", product="off", sip="auto"),
                        crj_anchor="early", crj="meeting", dispatch_log=False)
        a = ["match", "timeout", "transport_error", "match"]
        p = ["storage_error", "match", "match"]
        paths = [("A", fixture(self.root / "ah", a, ("http",))),
                 ("P", fixture(self.root / "pi", p, **controls)),
                 ("P", fixture(self.root / "ph", p, ("http",), **controls)),
                 ("A", fixture(self.root / "ai", a))]
        data = metrics.analyze(paths)
        for pair in data["pairs"]:
            if pair["left"][0] == pair["right"][0]:
                self.assertEqual(pair["control_changes"], {})
                continue
            self.assertEqual((pair["left"][0], pair["right"][0]), ("A", "P"))
            self.assertEqual(pair["control_changes"]["crj"], [None, "meeting"])
            self.assertEqual(pair["control_changes"]["crj_anchor"], [None, "early"])
            self.assertEqual(pair["control_changes"]["physical"], [None, controls["physical"]])
            changes = pair["groups"]["all"]["matches"]
            self.assertEqual((changes["lost"], changes["gained"], changes["retained"], changes["net"]), (2, 2, 0, 0))
            self.assertEqual(changes["lost_to"], dict(storage_error=1, unattempted=1))
            self.assertEqual(changes["gained_from"], dict(timeout=1, transport_error=1))
        bounds = data["runs"]["A/http"]["groups"]["all"]["capped_verified_sensitivity"]
        self.assertEqual(bounds["unknown"], dict(transport_error=1, unattempted=26))
        self.assertEqual(bounds["lower_wall_ns"]["total"], 300)
        self.assertEqual(bounds["upper_wall_ns"]["total"], 200 + 28 * 3_000_000_000)
        self.assertEqual(bounds["upper_wall_ns"]["n"], 30)

    def test_lost_and_gained_verified_tails_include_boundary_ties(self):
        a = fixture(self.root / "a", ["memory_limit"] + ["match"] * 29)
        b = fixture(self.root / "b", ["match"] * 29 + ["storage_error"], physical={"product": "anchors"})
        for path, reverse in ((a, False), (b, True)):
            rows = [parse(r) for r in (path / "samples.jsonl").read_bytes().splitlines()]
            for i, row in enumerate(reversed(rows) if reverse else rows):
                if row["status"] == "ok":
                    row["ids_ns"] = min(i, 28)
            write(path, "samples.jsonl", rows)
        pair = metrics.analyze([("A", a), ("P", b)])["pairs"][0]["groups"]["all"]
        self.assertEqual(pair["equal_verified"]["n"], 28)
        changes = pair["matches"]
        self.assertEqual(changes["lost_ids"], [ordered("gate")[-1].key])
        self.assertEqual(changes["gained_ids"], [ordered("gate")[0].key])
        for direction in ("lost_tail", "gained_tail"):
            self.assertEqual(changes[direction]["changed_clock_ns"]["total"], 28)
            for p in ("p95", "p99"):
                self.assertEqual(changes[direction][p], dict(cutoff_ns=28, verified=2, changed=1))

    def test_full_manifest_and_authenticated_subsets_never_mix(self):
        from paired_cases import FULL, PINS
        # No private queries. Keep the complete ID order and substitute the
        # hash of the empty-text test manifest for this unit test only.
        header = manifest(ordered("full"), "full")
        with patch.dict(SUPPORT, full_manifest_sha256=digest(encoded(header))):
            a = fixture(self.root / "a", ["match", "timeout"], **header)
            p = fixture(self.root / "p", ["error", "match"], **header, crj_anchor="frontier")
            report = metrics.analyze([("A", a), ("P", p)])
            group = report["pairs"][0]["groups"]["all"]
            self.assertEqual((group["selected"], group["matches"]["neither"]), (2658, 2656))
            gate = fixture(self.root / "gate", ["match"])
            with self.assertRaisesRegex(ValueError, "different boot, suite"):
                metrics.analyze([("A", a), ("P", gate)])
            write(p, "receipt.json", dict(parse((p / "receipt.json").read_bytes()), query_sha256={}))
            with self.assertRaisesRegex(ValueError, "query manifest"):
                metrics.analyze([("A", a), ("P", p)])

        def panel(label, name, rows, **controls):
            raw = Path(__file__).with_name("paired_cases").joinpath(name + ".json").read_bytes()
            return fixture(self.root / label, rows, suite="subset", panel=name,
                           query_sha256=parse(raw)["query_sha256"], case_list_sha256=PINS[name],
                           full_manifest_sha256=FULL, phase="timing", format="wdbench-subset-v1",
                           requested_anchor=controls.get("crj_anchor", "baseline"), **controls)

        a = panel("bindings-a", "bindings", ["match", "error", "match"])
        p = panel("bindings-p", "bindings", ["timeout", "match", "match"],
                  physical={"chain": "paid-heads"}, crj_anchor="resume", crj="paired", dispatch_log=False)
        other = panel("memory", "memory", ["match"])
        changes = metrics.analyze([("A", a), ("P", p)])["pairs"][0]["groups"]["all"]["matches"]
        self.assertEqual((changes["gained"], changes["lost"], changes["retained"]), (1, 1, 1))
        with self.assertRaisesRegex(ValueError, "different boot, suite"):
            metrics.analyze([("A", a), ("P", other)])

    def test_reject_crj_drift_timing_contamination_and_malformed_settings(self):
        a = fixture(self.root / "a", ["match"], crj="forward", dispatch_log=False)
        b = fixture(self.root / "b", ["match"], ("http",), crj="reverse", dispatch_log=False)
        d = fixture(self.root / "d", ["match"], diagnostic=True)
        with self.assertRaisesRegex(ValueError, "CRJ controls differ"):
            metrics.analyze([("A", a), ("A", b)])
        with self.assertRaisesRegex(ValueError, "diagnostic CRJ controls differ"):
            metrics.analyze([("A", a), ("B", fixture(self.root / "plain", ["match"]))], [("A", d)])
        for i, bad in enumerate((dict(trace_plan=True), dict(phase="diagnostic"), dict(crj="unknown"),
                                 dict(crj="observe", dispatch_log=False), dict(crj_bridge="bits"),
                                 dict(rayon_num_threads="x"), dict(cgroup_v2=None),
                                 dict(crj="forward", dispatch_log=False, crj_closed="vertices"))):
            test = fixture(self.root / str(i), ["match"], **bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                metrics.analyze([("A", a), ("P", test)])
        write(a, "crj.jsonl", [])
        with self.assertRaisesRegex(ValueError, "unexpected dispatch"):
            metrics.analyze([("A", a), ("B", b)])

    def test_conflicting_complete_reference_labels_are_not_gains(self):
        a = fixture(self.root / "a", ["match"])
        b = fixture(self.root / "b", ["match"])
        row = parse((b / "samples.jsonl").read_bytes())
        row["typed"][1] = "5" * 64
        write(b, "samples.jsonl", [row])
        with self.assertRaisesRegex(ValueError, "conflicting reference"):
            metrics.analyze([("A", a), ("P", b)])

    def test_nearest_rank_and_empty_sample(self):
        self.assertEqual(metrics.quantiles(range(100, 0, -1)), dict(p50=50, p95=95, p99=99))
        self.assertIsNone(metrics.distribution([])["p50"])
        self.assertIsNone(metrics.clocks([])["queries_per_s"])


if __name__ == "__main__":
    unittest.main()
