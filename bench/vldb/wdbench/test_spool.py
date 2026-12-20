"""Untimed spool tests on invented graphs, including complete and failed transfers."""
import contextlib
import hashlib
import io
import itertools
import json
import os
import subprocess
from types import SimpleNamespace
import unittest

import prepare
import reference
import run
import spool
from test_protocol import Fixture, body
from test_variant import DerivedFixture


class Integrity(Fixture):
    def test_missing_or_altered_terminal_bytes_cannot_yield_an_answer(self):
        data = body([], [{}]) + b" "
        path = self.root / "answer.json"
        frame = (1, len(data), prepare.digest(data))
        args = SimpleNamespace(max_rows=1, max_bytes=len(data), scratch_bytes=1)
        path.write_bytes(data)
        self.assertEqual(spool.check(path, frame, set(), args)["typed"], run.canonical(data, False))
        self.assertEqual(spool.check(path, (2, *frame[1:]), set(), args), {"status": "invalid_answer"})
        for invalid in [data[:-1], data[:-1] + b"\n"]:
            path.write_bytes(invalid)
            self.assertEqual(spool.check(path, frame, set(), args), {"status": "transport_error"})

    def test_ack_is_required_and_the_file_is_always_removed(self):
        case = prepare.Case("fixture", 1, b"?x1")
        path = self.root / "answer.json"
        data = body([], [])
        ack = f"ok 0 {len(data)} {prepare.digest(data)}\n".encode()
        current = SimpleNamespace(mode="jena", wall_limit=2, scratch=self.root, stop=lambda status: status,
                                  args=SimpleNamespace(max_rows=1, max_bytes=4096, scratch_bytes=1))
        for wire, status in [(ack, "invalid_answer"), (ack[:-1], "transport_error"), (b"", "transport_error"),
                             (b"timeout\n", "timeout"), (b"unknown\n", "transport_error")]:
            path.write_bytes(data)
            current.proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(wire))
            self.assertEqual(spool.attempt(current, case), {"status": status})
            self.assertFalse(path.exists())

    def test_primary_selection_checks_identity_and_all_attempts(self):
        self.patterns(b"?x1 ?x2 ?x3", b"<urn:s> <urn:p> ?x1")
        cases = prepare.cases(self.root, "gate")
        record = prepare.manifest(cases, "gate")
        record.update(dataset=run.DATASET, expected_triples=run.TRIPLES, manifest_sha256="manifest",
                      graph_variant="derived-55-v1", mapping_sha256="mapping", hdt_sha256="source")
        candidate = dict(record, source_hdt_sha256="source", binaries={"http": "binary"})
        primary = self.root / "receipt.json"
        primary.write_text(json.dumps(candidate))
        samples = self.root / "samples.jsonl"
        lines = [json.dumps(dict(case=c.key, mode="http", status="oversized_bytes")) + "\n" for c in cases]
        for missing in (lines[:-1], lines[::-1], lines + lines, [*lines[:-1], lines[-1][:-1]]):
            samples.write_text("".join(missing))
            with self.assertRaises(ValueError):
                spool.capped(self.root, record)
        samples.write_text("".join(lines))
        for key in ("manifest_sha256", "source_hdt_sha256", "query_sha256", "graph_variant",
                    "mapping_sha256", "blank_node_check"):
            primary.write_text(json.dumps({**candidate, key: "unrelated"}))
            with self.assertRaises(ValueError):
                spool.capped(self.root, record)


@unittest.skipUnless(os.getenv("WDBENCH_REFERENCE") and os.getenv("WDBENCH_HTTP"), "provide JVM and HTTP tools")
class Engines(DerivedFixture):
    def setUp(self):
        super().setUp()
        self.fixture("derived", True)
        self.plan.write_text(json.dumps(self.mapping))
        self.http = os.environ["WDBENCH_HTTP"]
        self.base = self.root / "base"
        self.jvm = [*self.options, "--variant", str(self.plan), "--index", str(self.index)]
        self.server = ["--http", self.http, "--cache-mb", "16"]
        self.build()

    def build(self):
        subprocess.run([self.http, "build-disk", self.root / "derived.nt", self.base, "--build-external"],
                       check=True, capture_output=True, timeout=60)

    def collect(self, name, code, *flags):
        output = self.root / name
        with contextlib.redirect_stdout(io.StringIO()):
            status = spool.main([str(self.root), str(self.base), str(self.source), str(output),
                                 *self.jvm, *self.server, "--require-complete", *flags])
        self.assertEqual(status, code)
        for p in output.iterdir():
            self.assertNotIn("urn:", p.read_text())
            self.assertNotIn("SELECT", p.read_text())
        samples = [json.loads(line) for line in (output / "samples.jsonl").read_text().splitlines()]
        for sample in samples:
            self.assertEqual(sample["status"] == "ok", "typed" in sample)
            self.assertEqual(sample["status"] == "ok", "wire_sha256" in sample)
        return samples, json.loads((output / "coverage.json").read_text())["all"]

    def large_bag(self):
        self.patterns(b"<urn:s> <urn:p> ?x1 . <urn:s> <urn:p> ?x2 . <urn:s> <urn:p> ?x3",
                      b"<urn:s> <urn:p> ?x1 . OPTIONAL { ?x2 <urn:q> ?x1 }",
                      b"<urn:s> <urn:r> <urn:s>", b"<urn:s> <urn:r> <urn:absent>")
        samples, totals = self.collect("large", 0, "--max-rows", str(55**3))
        self.assertEqual(totals["pair.agree"], 4)
        large = [s for s in samples if s["case"] == "fixture/1"]
        self.assertEqual(len(large), 2)
        self.assertNotEqual(large[0]["wire_sha256"], large[1]["wire_sha256"])
        # Compute the expected digest directly from the fixture in canonical order.
        terms = [{"type": "uri", "value": f"urn:alias:{i}"} for i in range(3, 57)]
        terms.append({"type": "literal", "value": "雪", "xml:lang": "x-wdbench"})
        cells = sorted(json.dumps(t, sort_keys=True, separators=(",", ":")).encode() for t in terms)
        expected = hashlib.sha256(b'["x1", "x2", "x3"]')
        for row in itertools.product(cells, repeat=3):
            expected.update(b"\n[" + b",".join(row) + b"]")
        for sample in large:
            self.assertEqual(sample["typed"], [55**3, expected.hexdigest()])
            self.assertGreater(sample["spill_bytes_peak"], 0)

    def test_untimed_large_bag_and_unbound_terms(self):
        self.large_bag()

    @unittest.skipUnless(os.getenv("WDBENCH_EXPORT"), "provide the optional wdbench-export binary")
    def test_untimed_rust_export(self):
        self.server = ["--ids-export", os.environ["WDBENCH_EXPORT"], "--cache-mb", "16"]
        self.large_bag()
        receipt = json.loads((self.root / "large/receipt.json").read_bytes())
        self.assertEqual(receipt["candidate_mode"], "ids_export")
        self.assertNotIn("http_sha256", receipt)
        self.assertIn("ids_export_sha256", receipt)
        # An existing capture cannot be overwritten or acknowledged as a new answer.
        existing = self.root / "occupied"
        existing.write_bytes(b"unchanged")
        process = subprocess.run([os.environ["WDBENCH_EXPORT"], self.base, "16", "10", "64", "58", "50000",
                                  existing], input=b"SELECT * WHERE { ?x1 ?x2 ?x3 }\n",
                                 check=True, capture_output=True, timeout=30)
        self.assertEqual(process.stdout, b"ready 58\nio_error\n")
        self.assertEqual(existing.read_bytes(), b"unchanged")
        for cap, expected in (("rows", 2), ("bytes", 4)):
            _, totals = self.collect(cap, 2, "--max-" + cap, "1")
            self.assertEqual(totals["ids_export.oversized_" + cap], expected)
            self.assertEqual(totals["pair.incomplete"], expected)

    def test_replay_union_caps_and_frozen_primary_files(self):
        self.patterns(b"?x1 ?x2 ?x3", b"<urn:s> <urn:p> ?x1 . <urn:s> <urn:p> ?x2", b"<urn:s> <urn:r> <urn:s>")
        primary = self.root / "candidate"
        oracle = self.root / "reference"
        with contextlib.redirect_stdout(io.StringIO()):
            run.main([str(self.root), str(self.base), str(primary), *self.server, "--fixture-triples", "58",
                      "--max-rows", "58"])
            reference.main([str(self.root), str(self.source), str(oracle), *self.jvm, "--max-bytes", "5000"])
        frozen = {p: p.read_bytes() for root in (primary, oracle) for p in root.iterdir()}
        flags = ["--capped-from", str(primary), "--capped-from", str(oracle)]
        samples, totals = self.collect("replay", 0, *flags)
        self.assertEqual(totals["pair.agree"], 2)
        self.assertEqual({s["case"] for s in samples}, {"fixture/1", "fixture/2"})
        for cap in ("rows", "bytes"):
            _, totals = self.collect(cap, 2, *flags, "--max-" + cap, "1")
            for name in ("http", "jena"):
                self.assertEqual(totals[name + ".oversized_" + cap], 2)
        self.assertTrue(all(p.read_bytes() == data for p, data in frozen.items()))

    def test_mismatch_is_retained_and_wrong_mapping_rejected(self):
        self.patterns(b"?x1 ?x2 ?x3")
        self.base = self.root / "different"
        path = self.root / "derived.nt"
        path.write_text(path.read_text().replace("urn:alias:6>", "urn:different>"))
        self.build()
        _, totals = self.collect("mismatch", 1)
        self.assertEqual(totals["pair.mismatch"], 1)
        self.mapping["iri"]["prefix"] = "urn:held:"
        self.plan.write_text(json.dumps(self.mapping))
        with self.assertRaisesRegex(RuntimeError, "startup verification"):
            self.collect("bad", 1)
        self.assertEqual((self.root / "bad/samples.jsonl").read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
