#!/usr/bin/env python3
"""Mutation tests and direct arithmetic checks. No subprocesses or file writes."""
from collections import Counter
from copy import deepcopy
import gzip
import json
from math import prod
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = r.read(r.DATA / "context.json")
        cls.images = r.read(r.DATA / "images.json")
        cls.loads = r.lines(r.DATA / "loads.jsonl")
        cls.sessions = r.lines(r.DATA / "sessions.jsonl")
        cls.full, cls.grade = r.reference()
        cls.stream = gzip.decompress((r.DATA / "indexes.jsonl.gz").read_bytes()).splitlines(keepends=True)
        cls.bodies = {p.stem: p.read_bytes() for p in (r.DATA / "bodies").glob("*.json")}
        cls.tables, cls.totals = r.analyze()

    def test_all_tables(self):
        for name, table in self.tables.items():
            r.check_table(r.HERE / "tables" / (name + ".tsv"), table)
        self.assertEqual(len(self.totals), 4)
        self.assertEqual(list(self.totals.values()), [[1152, 2232, 212400]] * 4)

    def test_counterbalancing(self):
        for api in r.APIS:
            blocks = [row for row in r.schedule() if row[2] == api]
            by_position = Counter((pos, arm) for _, pos, _, arm in blocks)
            self.assertEqual(by_position, Counter((p, a) for p in range(1, 7) for a in r.ARMS))
            neighbors = Counter((a[3], b[3]) for a, b in zip(blocks, blocks[1:]) if a[0] == b[0])
            self.assertEqual(neighbors, Counter((a, b) for a in r.ARMS for b in r.ARMS if a != b))

    def test_wrong_candidate_binary(self):
        bad = deepcopy(self.context)
        bad["binaries"]["patched_http"] = bad["binaries"]["clean_http"]
        with self.assertRaisesRegex(ValueError, "wrong study"):
            r.verify_context(bad)

    def test_wrong_limit_and_events(self):
        c = deepcopy(self.context)
        c["cgroups"]["build_before"]["memory.max"] += 1
        with self.assertRaisesRegex(ValueError, "cgroup"):
            r.verify_context(c)
        c = deepcopy(self.context)
        c["cgroups"]["query_after"]["memory.events"]["oom"] += 1
        with self.assertRaisesRegex(ValueError, "cgroup"):
            r.verify_context(c)

    def test_wrong_directory_size(self):
        bad = deepcopy(self.images)
        bad["images"]["repeat"]["files"]["pos"]["directory_B"] += 1
        with self.assertRaisesRegex(ValueError, "frame accounting"):
            r.verify_images(bad)

    def test_changed_snapshot_hash(self):
        bad = deepcopy(self.images)
        bad["images"]["stock"]["sha256"]["pos"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "V5 controls"):
            r.verify_images(bad)

    def test_load_coverage(self):
        with self.assertRaisesRegex(ValueError, "fifty"):
            r.load_analysis(self.context, self.images["images"], self.loads[:-1])

    def test_load_mutations(self):
        job = r.read(r.DATA / "plan.json")["jobs"][0]
        def check(record):
            r.verify_load(job, record, self.images["images"]["stock"], self.context)
        for field, key, value in [("build", "rc", 1), ("verify", "reason", "timeout"),
                                  ("build", "wall_ns", 1), ("build", "samples", 0),
                                  ("build", "vanished", 1000)]:
            record = deepcopy(self.loads[0])
            record[field][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(record)
        record = deepcopy(self.loads[0])
        record["build"]["disk_peak"]["temporary_allocated_B"] += 1
        with self.assertRaisesRegex(ValueError, "disk maximum"):
            check(record)
        record = deepcopy(self.loads[0])
        record["verify_offsets_ns"].pop()
        with self.assertRaisesRegex(ValueError, "sample count"):
            check(record)

    def test_worker_status(self):
        for k, v in [("signals", []), ("exit", 0), ("stage", "starting"), ("completed", 31),
                     ("ready_after_ns", 0), ("resident_before_bytes", 4096), ("ranges", "1"),
                     ("timeout", True), ("timed_out_slots", [2]), ("peak_rss_kib", 1)]:
            worker = dict(self.sessions[0]["workers"]["http"])
            worker[k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.worker(worker, "http", "stock")

    def test_session_status(self):
        for key, value in [("planned", 63), ("passed", 63), ("grade_rc", 1), ("image_slot", 6),
                           ("api_order", ["http", "embedded"]), ("failures", ["timeout"])]:
            slot = dict(self.sessions[0])
            slot[key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                r.verify_session(slot, 1, self.images["images"]["stock"], self.context, next(r.schedule()))

    def test_session_coverage(self):
        for stream in (self.stream[:-1], [self.stream[1], *self.stream[1:]]):
            with self.assertRaises(ValueError):
                r.query_records(self.context, self.images["images"], self.loads,
                                self.sessions, stream, self.bodies)

    def test_response_metadata(self):
        for k, v in [("mode", "patch"), ("pass", "repeat"), ("status", "timeout"), ("bytes", 0),
                     ("id", "q01"), ("ordinal", 3), ("query_sha256", "0" * 64), ("elapsed_ns", 0),
                     ("http_status", 500), ("media", "text/html")]:
            row = r.parse(self.stream[32])
            row[k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.response(row, self.full[0], ("stock", "http", "fresh", 0), self.bodies, self.grade)

    def test_body_changed_without_rehash(self):
        row = r.parse(self.stream[0])
        bodies = dict(self.bodies)
        bodies[row["sha256"]] += b" "
        with self.assertRaisesRegex(ValueError, "body bytes"):
            r.response(row, self.full[0], ("stock", "embedded", "fresh", 0), bodies, self.grade)

    def rehashed(self, i, blob):
        row = r.parse(self.stream[i])
        h = r.sha(blob)
        row.update(sha256=h, bytes=len(blob))
        with self.assertRaises(ValueError):
            r.response(row, self.full[i], ("stock", "embedded", "fresh", i), {h: blob}, self.grade)

    def test_rehashed_lexical_and_shape_mutations(self):
        body = self.bodies[r.parse(self.stream[0])["sha256"]]
        for blob in (body.replace(b'"512"', b'"0512"'), body.replace(b"#integer", b"#decimal"),
                     body.replace(b'"head":', b'"head":{},"head":')):
            self.rehashed(0, blob)

    def test_rehashed_order_and_multiplicity(self):
        for mutation in ("reverse", "drop", "duplicate"):
            obj = deepcopy(self.full[14]["body"])
            answers = obj["results"]["bindings"]
            if mutation == "reverse":
                answers.reverse()
            elif mutation == "drop":
                answers.pop()
            else:
                answers[-1] = answers[0]
            self.rehashed(14, json.dumps(obj).encode())

    def test_primary_ratios_and_losses(self):
        expected = {("embedded", "fresh"): (4, 97), ("embedded", "repeat"): (8, 116),
                    ("http", "fresh"): (3, 100), ("http", "repeat"): (7, 107)}
        pairs = self.tables["pairs"][1:]
        self.assertEqual(len(pairs), 5376)
        for row in self.tables["contrasts"][1:]:
            group = [x for x in pairs if x[:4] == row[:4]]
            self.assertEqual(len(group), 192)
            summed = [sum(x[7] for x in group if x[4] == b) /
                      sum(x[8] for x in group if x[4] == b) for b in range(1, 13)]
            self.assertAlmostEqual(row[4], prod(summed) ** (1 / 12), places=13)
            losses = sum(x > 1 for x in summed), sum(x[9] > 0 for x in group)
            self.assertEqual(tuple(row[8:10]), losses)
            if row[2:4] == ["reuse", "offsets"]:
                self.assertEqual(losses, expected[tuple(row[:2])])

    def test_sensitivity(self):
        observations = self.tables["by_query"][1:]
        for api in r.APIS:
            for phase in r.PASSES:
                group = [x for x in observations if x[:4] == [api, phase, "reuse", "offsets"]]
                self.assertEqual(len(group), 16)
                if phase == "fresh":
                    self.assertEqual([x[5] for x in group if x[-1] > 1], ["q15_subject"])
                else:
                    self.assertGreater(min(x[-1] for x in group), 1)

    def test_quantile_convention(self):
        self.assertEqual([r.pct(list(range(192, 0, -1)), p) for p in (.5, .95, .99)], [96, 183, 191])


if __name__ == "__main__":
    unittest.main()
