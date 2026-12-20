"""The recommended run includes refusals, cold starts and warm samples."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from open_ablation import POLICIES, PROFILES, generate, plan
from open_metrics import check_event, check_sample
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

    def review(self, batch, stream, fixture):
        manifest, receipt = batch["manifest"], batch["receipt"]
        files = defaultdict(bytearray)
        files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
        arms = list(manifest["policy_controls"])
        # These two historical trials predate the support, closed, bridge and
        # domain arms. Verify their exact old layout without weakening inspect().
        for arm, values in manifest["policy_controls"].items():
            current = controls(arm)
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
