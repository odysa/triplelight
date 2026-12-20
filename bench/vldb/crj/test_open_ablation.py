"""The recommended run includes refusals, cold starts and warm samples."""
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from open_ablation import EXPERIMENTS, POLICIES, PROFILES, SUITES, generate, plan
from open_metrics import ORBIT_TAGS, TRANSPOSE_TAGS, check_event, check_sample
from replay_campaign import check_fixture
from trials import checksum, controls, schedule


class OpenAblation(unittest.TestCase):
    def test_attempt_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            queries = {name: len(generate(Path(tmp) / name, **profile)["cases"])
                       for name, profile in PROFILES.items()}
        self.assertEqual(queries, {"default": 28, "pressure": 5})
        jobs = list(plan(PROFILES, ["ids", "http"], [1, 8], ["diagnostics", "timed"]))
        self.assertEqual(len(set(jobs)), 14)
        diagnostics = sum(queries[p] for p, _, _, s in jobs if s == "diagnostics")
        timing = sum(queries[p] for p, _, _, s in jobs if s == "timed")
        self.assertEqual(diagnostics * len(POLICIES), 1056)
        self.assertEqual(timing * len(POLICIES) * 2 * 2 * (1 + 3), 9728)

    def test_orbit_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            queries = {name: len(generate(Path(tmp) / name, **profile)["cases"])
                       for name, profile in EXPERIMENTS.items()}
        self.assertEqual(queries, {"default": 28, "pressure": 5, "orbit": 32})
        jobs = list(plan(EXPERIMENTS, ["ids", "http"], [1, 8], ["diagnostics", "timed"]))
        self.assertEqual(len(set(jobs)), 20)
        arms = ("main", "disabled", "open-count", "open-compact", *ORBIT_TAGS)
        attempts = Counter()
        for profile, _, _, stage in jobs:
            factor = 1 if stage == "diagnostics" else 2 * 2 * (1 + 3)
            attempts[stage] += queries[profile] * len(arms) * factor
        self.assertEqual(attempts, dict(diagnostics=2340, timed=20160))

    def test_sparse_projection_schedule(self):
        profiles = ("default", "pressure", "transpose", "spray")
        with tempfile.TemporaryDirectory() as tmp:
            counts = {key: len(generate(Path(tmp) / key, **SUITES[key])["cases"]) for key in profiles}
        self.assertEqual(counts, dict(default=28, pressure=5, transpose=30, spray=4))
        arms = ("main", "disabled", "open-count", "open-compact", "open-orbit", *TRANSPOSE_TAGS)
        attempts = Counter()
        for suite, _, _, stage in plan(profiles, ["ids", "http"], [1, 8], ["diagnostics", "timed"]):
            attempts[stage] += counts[suite] * len(arms) * (1 if stage == "diagnostics" else 16)
        self.assertEqual(attempts, dict(diagnostics=2144, timed=19456))

    def test_sparse_posting_projection_rejects_work_or_attribution_drift(self):
        expected = dict(step=128, suffix=3, overlap=1, rows=387, projection=dict(keys=1, edges=1),
                        work=dict(active_rows=2, max_active=2, pivot_values=127, residual_values=1))
        case, settings = dict(expected=expected), dict(diagnostics=True, memory_mib=1)
        event = dict(v=1, elapsed_ns=1, strategy="open-transpose", rows=1, suffix_edges=3,
                     multiplicity=387, overlap_keys=1, transpose_keys=1, transpose_edges=1,
                     transpose_passes=2, transpose_visits=1, transpose_bytes=16,
                     transpose_frontier=64, transpose_declined=False, induced_seeks=0,
                     transpose_probes=12, pivot_bytes=64, membership_seeks=1, shifted=1,
                     pivot_declined=False, fallback=False, **expected["work"])
        sample = dict(status="ok", arm="open-transpose", open_stats=[event])
        check_sample(sample, case, settings)
        for corrupt in (dict(transpose_probes=0), dict(transpose_probes=999),
                        dict(transpose_keys=0), dict(transpose_bytes=32), dict(transpose_visits=0),
                        dict(transpose_passes=1), dict(transpose_frontier=65), dict(induced_seeks=3),
                        dict(transpose_declined=0), dict(transpose_declined=True)):
            with self.assertRaises(ValueError):
                check_sample(dict(sample, open_stats=[dict(event, **corrupt)]), case, settings)
        for policy in ("open-selective", "open-hybrid", "open-compact"):
            with self.assertRaises(ValueError):
                check_sample(dict(sample, arm=policy), case, settings)

    def test_cover_must_be_complete_or_resolve_a_single_remainder(self):
        answer = dict(step=4, suffix=4, overlap=4, rows=11,
                      work=dict(active_rows=10, max_active=3, pivot_values=4, residual_values=6))
        event = dict(strategy="open-recover", suffix_edges=4, rows=1, multiplicity=11, overlap_keys=4,
                     orbit_probes=18, orbit_bytes=384, orbit_extensions=0, orbit_attempts=2,
                     recovered_roots=1, chain_roots=1, cover_roots=3, reciprocal_roots=0,
                     compact_roots=0, partial_roots=0,
                     **{"logical_" + key: value for key, value in answer["work"].items()})
        check_event(event, answer, 1)
        declined = dict(event, strategy="open-count", fallback=True, pivot_declined=True,
                        rows=0, multiplicity=0, recovered_roots=0)
        check_event(declined, answer, 1)
        with self.assertRaises(ValueError):
            check_event(dict(declined, orbit_probes=65), answer, 1)
        for corrupt in (dict(strategy="open-cover"), dict(orbit_probes=65), dict(orbit_bytes=513),
                        dict(orbit_attempts=1), dict(pivot_bytes=0), dict(logical_max_active=4),
                        dict(recovered_roots=0), dict(cover_roots=4), dict(partial_roots=1),
                        dict(cover_roots=2, chain_roots=2, recovered_roots=2)):
            with self.assertRaises(ValueError):
                check_event(dict(event, **corrupt), answer, 1)

    def test_zero_active_and_attempted_fallback(self):
        answer = dict(rows=10, suffix=10, overlap=0, step=3,
                      work=dict(active_rows=0, pivot_values=0, residual_values=0, max_active=0))
        event = dict(strategy="open-compact", suffix_edges=10, multiplicity=10,
                     overlap_keys=0, rows=1, pivot_bytes=0, membership_seeks=0,
                     induced_seeks=0, shifted=0, **answer["work"])
        check_event(event, answer, 1)
        check_event(dict(strategy="open-count", fallback=True, suffix_edges=10), answer, 1)
        for corrupt in (dict(strategy="unknown", fallback=True), dict(shifted=-1), dict(rows=True),
                        dict(shifted=193), dict(induced_seeks=-1), dict(max_active=1)):
            with self.assertRaises(ValueError):
                check_event(dict(event, **corrupt), answer, 1)

    def test_active_and_timed_workers_cannot_exchange_counters(self):
        answer = dict(suffix=9, rows=9, overlap=0, work={"visited": 0})
        case = dict(expected=answer)
        event = dict(v=1, elapsed_ns=7, strategy="open-count", suffix_edges=9, multiplicity=9,
                     overlap_keys=0, rows=1, visited=0, fallback=False, pivot_declined=True)
        worker = dict(arm="open-compact", status="ok", open_stats=[event])
        settings = dict(diagnostics=True, memory_mib=1)
        self.assertEqual(check_sample(worker, case, settings), [event])
        for change in (dict(arm="disabled"), dict(arm="open-count"), dict(open_stats=[]),
                       dict(open_stats=[event, event]), dict(open_stats=[dict(event, fallback=1)]),
                       dict(open_stats=[dict(event, strategy="open-pivot")])):
            with self.assertRaises(ValueError):
                check_sample(dict(worker, **change), case, settings)
        with self.assertRaises(ValueError):
            check_sample(worker, case, dict(settings, diagnostics=False))


class PilotEvidence(unittest.TestCase):
    def test_reconstruct_every_synthetic_sidecar_from_the_sample_stream(self):
        base = Path(__file__).resolve().parents[2] / "results/crj-open/synthetic"
        with tempfile.TemporaryDirectory() as tmp:
            suites = {}
            for name, profile in PROFILES.items():
                path = Path(tmp) / name
                suites[name] = generate(path, **profile), checksum(path / "manifest.json")
            for name, counts in (("preflight", dict(ok=382, memory_limit=80)),
                                 ("smoke", dict(ok=54, memory_limit=66))):
                outcomes = Counter()
                with (base / (name + ".jsonl")).open("rb") as stream:
                    for line in stream:
                        batch = json.loads(line)
                        outcomes.update(self.review(batch, stream, suites[batch["suite"]]))
                self.assertEqual(outcomes, counts)

    def test_eager_and_deferred_orbit_diagnostics(self):
        base = Path(__file__).resolve().parents[2] / "results/crj-open/orbit"
        with tempfile.TemporaryDirectory() as tmp:
            suites = {}
            for name, profile in EXPERIMENTS.items():
                path = Path(tmp) / name
                suites[name] = generate(path, **profile), checksum(path / "manifest.json")
            for version, counts in (("eager", dict(ok=256)), ("deferred", dict(ok=2008, memory_limit=72))):
                expected = {("orbit", "http", 8)} if version == "eager" else {
                    (suite, mode, cap) for suite in suites for mode in ("ids", "http") for cap in (1, 8)}
                outcomes = Counter()
                with gzip.open(base / (version + ".jsonl.gz"), "rb") as stream:
                    for line in stream:
                        batch = json.loads(line)
                        manifest = batch["manifest"]
                        expected.remove((batch["suite"], manifest["mode"], manifest["memory_mib"]))
                        self.assertTrue(manifest["diagnostics"])
                        self.assertEqual((manifest["threads"], manifest["cache_mib"]), (2, 128))
                        self.assertEqual(list(manifest["policy_controls"]),
                                         ["disabled", "open-count", "open-compact", *ORBIT_TAGS])
                        outcomes.update(self.review(batch, stream, suites[batch["suite"]], historical=False))
                self.assertEqual(expected, set())
                self.assertEqual(outcomes, counts)

    def review(self, batch, stream, fixture, historical=True):
        manifest, receipt = batch["manifest"], batch["receipt"]
        files = defaultdict(bytearray)
        files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
        arms = list(manifest["policy_controls"])
        # These two historical trials predate the support, closed, bridge and
        # domain arms. Verify their exact old layout without weakening inspect().
        for arm, values in manifest["policy_controls"].items():
            current = controls(arm)
            if historical:
                for key in ("support", "closed", "bridge", "domain"):
                    self.assertIsNone(current.pop(key))
            self.assertEqual(values, current)
        order = [(0, arm) for arm in arms] if manifest["diagnostics"] else list(schedule(arms, 1))
        self.assertEqual(manifest["schedule"], [list(v) for v in order])
        rows = defaultdict(list)
        counts = Counter()
        for index, (block, arm) in enumerate(order):
            for key in manifest["query_sha256"]:
                for repeat in range(-manifest["warmups"], manifest["runs"]):
                    line = next(stream)
                    files["samples.jsonl"] += line
                    sample = json.loads(line)
                    self.assertEqual((sample["block"], sample["worker"], sample["arm"],
                                      sample["id"], sample["repeat"]), (block, index, arm, key, repeat))
                    self.assertEqual("batches" in sample, manifest["diagnostics"])
                    for field, log in (("batches", "events"), ("open_stats", "open")):
                        if field in sample:
                            output = files[f"{log}-{index}.jsonl"]
                            for event in sample[field]:
                                output += (json.dumps(event, separators=(",", ":")) + "\n").encode()
                    rows[arm].append(sample)
                    counts[sample["status"]] += 1
        self.assertEqual({name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
                         receipt["digests"])
        self.assertEqual(counts, receipt["counts"])
        check_fixture(manifest, rows, *fixture)
        return counts
