"""Generate compressed synthetic records against the public V3 reference. No workers or graph."""

from contextlib import redirect_stdout
from functools import lru_cache
import gzip
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bench.vldb.wdbench import gap_compare as report, gap_pack, gap_provenance, test_gap_pack as fixture
from bench.vldb.wdbench import test_gap_cache as cache
from audit_pack import encoded, ordered, parse
from owned_audit import lines
from prepare import digest
import run


def run_record(key, mode, value, known, blanks):
    if isinstance(value, int):
        fields = {"id_rows": value} if mode == "ids" else {"observed_rows": value, "bytes": 1500}
        return fixture.frame(key, mode, "oversized_rows", **fields)
    if value is None:
        return fixture.frame(key, mode, "memory_limit")
    row = fixture.frame(key, mode, "ok", typed=value, bytes=100 + value[0])
    if mode == "ids":
        row["id_rows"] = value[0]
    if key in blanks:
        row["blank_nodes"] = blanks[key]
    row["reference"] = run.compare(row, known.get(key))
    return row


def archive(name, proof, selected, known, blanks, extra, unknown):
    arm, mode = name.split("-")
    proof = dict(proof, binaries=dict(proof["binaries"]))
    for binary in gap_provenance.WORKERS.values():
        proof["binaries"][binary] = digest((arm + binary).encode())
    config = dict(fixture.CONFIG, query_manifest_sha256=gap_provenance.SUPPORT["full_manifest_sha256"],
                  boot_sha256="1" * 64, kernel_sha256="2" * 64, blank_node_check=run.ISOLATED_BNODES,
                  binaries={mode: proof["binaries"][gap_provenance.WORKERS[mode]]},
                  timestamp=f"2026-12-20T12:0{report.ORDER.index(name)}:00Z")
    del config["crj_anchor"]
    if arm == "P":
        config.update(physical={"chain": "paid-pivots", "product": "anchors", "sip": "auto"},
                      crj_anchor="frontier", crj="meeting", dispatch_log=False)
    complete = ["c2rpqs/462", extra, "multiple_bgps/139" if arm == "P" else "paths/128"]
    values = {k: known[k] for k in complete} | {unknown[0]: [2, digest(b"unverified")], unknown[1]: 100001}
    rows = [run_record(c.key, mode, values.get(c.key), known, blanks) for c in selected]
    for row in rows:
        if arm == "P" and row["case"] == extra:
            row.update(wall_ns=20)
            row[mode + "_ns"] = 16
    coverage = run.coverage(selected, {mode: {r["case"]: r for r in rows}})
    pack = dict(format=gap_pack.FORMAT, source_revision=report.REVISIONS[arm],
                receipt_sha256=digest(name.encode()), reference_sha256=report.V3, config=config,
                provenance=proof, samples=rows, samples_sha256=digest(lines(rows)),
                coverage_sha256=digest(encoded(coverage)), cgroups_sha256=None, crj_sha256=None, workers=None)
    pack["summary"] = gap_pack.replay(pack)
    return pack


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse the same checked public references across immutable synthetic runs.
        cached = patch.object(gap_provenance, "reference_data", lru_cache()(gap_provenance.reference_data))
        cached.start()
        cls.addClassCleanup(cached.stop)
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        fixture.evidence(cls.root)
        proof = gap_provenance.evidence(cls.root)
        selected = ordered("full")
        cls.keys = [c.key for c in selected]
        known, _, blanks = gap_provenance.reference_data(run.ISOLATED_BNODES, report.V3)
        cls.extra = next(k for k in blanks if k != "c2rpqs/526")
        cls.unknown = [k for k in cls.keys if k not in known][:2]
        cls.packs, cls.paths = {}, []
        for name in report.ORDER:
            pack = archive(name, proof, selected, known, blanks, cls.extra, cls.unknown)
            path = cls.root / (name + ".json.gz")
            path.write_bytes(gzip.compress(encoded(pack), compresslevel=1, mtime=0))
            cls.paths.append(str(path))
            cls.packs[name] = pack | {"archive_sha256": digest(path.read_bytes())}

    def test_public_round_trip_and_all_six_joins(self):
        output = self.root / "answers.json"
        with redirect_stdout(StringIO()):
            self.assertEqual(report.main([*self.paths, "--output", str(output)]), 0)
            raw = output.read_bytes()
            self.assertEqual(report.main([*self.paths, "--check", str(output), "--sha256", digest(raw)]), 0)
        data = parse(raw)
        self.assertEqual(data["references"], dict(ordinary_v2=1223, isolated_v2_extra=1,
                                                  isolated_v3_extra=25, no_reference=1409))
        self.assertEqual(len(data["pairs"]), 6)
        self.assertEqual(sum(data["completion_masks"].values()), 2658)
        self.assertEqual(data["completion_masks"]["1111"], 3)
        self.assertEqual(data["verified_masks"]["1111"], 2)
        self.assertEqual(data["all_four"], dict(complete=3, equal_answers=3, equal_unverified=1, verified=2))
        self.assertIn("multiple_bgps/139", data["newly_verified_any_run"])
        for name, result in data["runs"].items():
            self.assertEqual(result["complete"], 4)
            self.assertEqual(result["verified"], 3)
            self.assertEqual(result["verified_beyond_ordinary_v2"], [self.extra])
            self.assertIn("c2rpqs/462", result["verified_beyond_prior_schedules"])
            self.assertEqual(result["by_reference"]["ordinary_v2"]["match"], 2)
            self.assertEqual(result["by_reference"]["no_reference"]["unverified"], 1)
        for key in ("A-http/P-http", "A-ids/P-ids"):
            pair = data["pairs"][key]
            self.assertEqual(pair["equal_unverified"], 1)
            self.assertEqual(pair["count_only"], {"tie": 1})
            self.assertEqual(pair["all_count_ties"], 4)
            self.assertEqual(pair["gained_matches"], ["multiple_bgps/139"])
            self.assertEqual(pair["lost_completion"], ["paths/128"])
        for token in (b"wall_ns", b"http_ns", b"ids_ns", b"timestamp", b"private note", b"private/path"):
            self.assertNotIn(token, raw)

    def test_timed_replay_full_denominators_and_directions(self):
        output = self.root / "paired.json"
        with redirect_stdout(StringIO()):
            self.assertEqual(report.main([*self.paths, "--timing", "--output", str(output)]), 0)
            raw = output.read_bytes()
            self.assertEqual(report.main([*self.paths, "--timing", "--check", str(output), "--sha256", digest(raw)]), 0)
        comparison = parse(raw)
        self.assertEqual(comparison["format"], "wdbench-gap-paired-v1")
        result = comparison["performance"]
        self.assertEqual(result["protocol"]["reference_sha256"], report.V3)
        self.assertEqual(len(result["pairs"]), 4)
        for label, run in result["runs"].items():
            self.assertEqual(run["inputs"]["archive_sha256"], self.packs[label.replace("/", "-")]["archive_sha256"])
            self.assertIsNone(run["memory"])
            group = run["groups"]["all"]
            self.assertEqual((group["selected"], group["attempted"], group["correct"]), (2658, 2658, 3))
            self.assertEqual(group["failed_attempts"], 2654)
            self.assertEqual(group["all_attempt_wall_ns"]["total"], 2658 * 12 + (8 if label.startswith("P") else 0))
        for pair in result["pairs"]:
            common = pair["groups"]["all"]["equal_verified"]
            if pair["left"][0] == pair["right"][0]:
                self.assertNotIn("left_over_right", common)
                self.assertNotIn("right_over_1_5x", common)
            else:
                self.assertEqual((pair["left"][0], pair["right"][0]), ("A", "P"))
                self.assertEqual(common["n"], 2)
                self.assertEqual(common["right_over_1_5x"], [[self.extra, 10, 16]])
                self.assertEqual(common["right"]["clock_ns"]["p99"], 16)
                self.assertEqual(common["left_over_right"]["total_ratio"], 20 / 26)

    def test_timing_requires_calibrated_policy_and_positive_clocks(self):
        packs = dict(self.packs)
        for name in ("P-http", "P-ids"):
            config = dict(packs[name]["config"], crj_anchor="early")
            packs[name] = dict(packs[name], config=config)
        with self.assertRaisesRegex(ValueError, "timed treatment"):
            report.compare(packs, timing=True)
        pack = self.packs["A-ids"]
        rows = [dict(r, ids_ns=0) if r["case"] == self.extra else r for r in pack["samples"]]
        with self.assertRaisesRegex(ValueError, "complete clock"):
            report.compare({**self.packs, "A-ids": dict(pack, samples=rows)}, timing=True)

    def test_public_residency_and_worker_accounting(self):
        gauges = dict.fromkeys(fixture.attempts.GAUGES, 1)
        delta = gauges | {k + "_delta": 0 for k in fixture.attempts.COUNTERS}
        snap = gauges | dict.fromkeys(fixture.attempts.COUNTERS, 0)
        packs = {}
        for slot, (name, old) in enumerate(self.packs.items(), 1):
            arm, mode = name.split("-")
            config = dict(old["config"], cgroup_v2=fixture.GROUP, boot_sha256=cache.BOOT)
            leaf = dict(mode=mode, start=1, reason="complete", worker_exit=-15,
                        controls=fixture.GROUP, ready=snap, final=dict(snap, peak_bytes=4000))
            rows = [dict(row, cgroup=delta) for row in old["samples"]]
            start = slot * 2_000_000_000
            before = dict(cache.observation(start, True), manifest_sha256=config["manifest_sha256"])
            after = dict(cache.observation(start + 20 + 10**9, False), manifest_sha256=config["manifest_sha256"])
            pair = dict(before=before, after=after, boot_sha256=cache.BOOT, exit_code=int(arm == "P"))
            record = {k: old[k] for k in gap_pack.FIELDS}
            record.update(format=gap_pack.RESIDENCY, config=config, residency=pair, workers=[leaf],
                          cgroups_sha256=digest(lines([leaf])), samples=rows, samples_sha256=digest(lines(rows)))
            record["summary"] = gap_pack.replay(record)
            path = self.root / ("cold-" + name + ".gz")
            path.write_bytes(gzip.compress(encoded(record), compresslevel=1, mtime=0))
            packs[name] = report.load(path)
        data = report.compare(packs, timing=True)
        self.assertFalse(data["clean"])
        self.assertIn("exit_code", data["runs"]["P-http"]["issues"])
        for result in data["performance"]["runs"].values():
            self.assertEqual(result["memory"]["max_worker_peak_bytes"], 4000)
            self.assertEqual(result["residency"]["campaign_per_s"], dict(attempted=2658, complete=4, correct=3))

    def test_reject_different_cohorts_caps_and_modes(self):
        for name, patch_data in (
            ("A-ids", {"source_revision": "f" * 40}),
            ("A-http", {"reference_sha256": report.gap_isolated.BASE}),
            ("P-http", {"config": {"timestamp": "2026-12-20T12:00:00Z"}}),
            ("P-ids", {"config": {"boot_sha256": "b" * 64}}),
            ("P-ids", {"config": {"max_rows": 90000}}),
            ("A-ids", {"config": {"crj_anchor": "early"}}),
            ("P-http", {"config": {"physical": {"sip": "auto"}}}),
            ("P-http", {"config": {"dispatch_log": True}}),
            ("P-ids", {"config": {"binaries": {"http": "1" * 64}}}),
            ("A-http", {"provenance": {"store": fixture.STORE | {"pos": "f" * 64}}}),
            ("P-http", {"provenance": {"binaries": fixture.BIN}}),
            ("P-ids", {"samples": []}),
        ):
            original = self.packs[name]
            updates = {k: (original[k] | v if isinstance(v, dict) else v) for k, v in patch_data.items()}
            with self.subTest(name=name, fields=list(updates)), self.assertRaises(ValueError):
                report.bind(self.packs | {name: original | updates}, self.keys)

    def test_unverified_same_count_mismatch_and_conflicting_caps(self):
        target = self.unknown[0]
        pack = self.packs["P-http"]
        revised = []
        for r in pack["samples"]:
            if r["case"] == target:
                r = dict(r, typed=[2, digest(b"different bag")])
            elif r["case"] == self.unknown[1]:
                r = dict(r, observed_rows=100002)
            revised.append(r)
        corrupt = pack | {"samples": revised}
        with self.assertRaisesRegex(ValueError, "sample hash"):
            gap_pack.replay({k: corrupt[k] for k in gap_pack.FIELDS})
        changed = {k: corrupt[k] for k in gap_pack.FIELDS}
        changed["samples_sha256"] = digest(lines(revised))
        changed["summary"] = gap_pack.replay(changed)
        self.assertEqual(changed["summary"]["issues"], [])
        path = self.root / "mismatch.gz"
        path.write_bytes(gzip.compress(encoded(changed), mtime=0))
        data = report.compare(self.packs | {"P-http": report.load(path)})
        self.assertFalse(data["clean"])
        self.assertEqual(list(data["conflicting_answers"]), [target])
        self.assertEqual(data["conflicting_counts"], [self.unknown[1]])
        pair = data["pairs"]["P-ids/P-http"]
        self.assertEqual(pair["tied_count_different_answer"], [target])
        self.assertEqual(pair["count_only"], {"disagree": 1})

    def test_normalized_blank_count_and_typed_wrong_are_distinct(self):
        a = dict(status="ok", reference="match", typed=[2, "a" * 64], blank_nodes=1)
        b = dict(a, reference="mismatch", typed=[2, "b" * 64])
        pair = report.pair({"a": a, "b": a}, {"a": b, "b": dict(a, blank_nodes=2)})
        self.assertEqual(pair["lost_matches"], ["a"])
        self.assertFalse(pair["lost_completion"])
        self.assertEqual(pair["different_answers"], ["a", "b"])
