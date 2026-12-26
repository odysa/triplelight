"""Offline replay, disclosure checks and accounting controls. No database required."""
from collections import Counter
from decimal import Decimal
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import peer_diagnostic as audit
import peer_diagnostic_pack as export


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.data = audit.unpack(audit.read(audit.OUT / "receipts.json.gz"))

    def test_published_report(self):
        result = audit.replay(self.data)
        self.assertEqual(audit.encode(result, pretty=True), audit.read(audit.OUT / "report.json"))
        self.assertFalse(result["qualified"])
        self.assertIsNone(result["retry"]["count"])
        self.assertEqual(result["first"]["read_ahead_bytes"], 49152)
        self.assertEqual(result["surrogate"]["changed_without_loss"], 5295170)
        self.assertEqual(result["direct"]["body_bytes"], 10514870)
        self.assertEqual(result["direct"]["remaining_source"], 1253449947)
        for stage, size in (("gate", 30), ("full", 2658)):
            row = result["workload"][stage]
            self.assertEqual(row["blocked"], size)
            self.assertEqual(row["issued"], 0)
            self.assertIsNone(row["throughput"])

    def test_export_roundtrip(self):
        files = export.pack(self.data)
        self.assertEqual(audit.unpack(files["receipts.json.gz"]), self.data)
        self.assertEqual(files["report.json"], audit.read(audit.OUT / "report.json"))

    def test_digest_precedes_export(self):
        self.data["unapproved"] = "new field"
        with self.assertRaisesRegex(ValueError, "unapproved"):
            export.pack(self.data)

    def test_no_duplicate_fields(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit.decode('{"exit":1,"exit":0}')

    def test_projection_boundary(self):
        forbidden = {"machine", "kernel", "boot_sha256", "started_ns", "finished_ns", "host",
                     "subject", "predicate", "ordinal", "request_sha256", "response_sha256",
                     "bindings", "query", "command", "filename", "path"}

        def visit(value):
            if isinstance(value, dict):
                # The one aggregate response digest is reproducible from a public
                # integer. No individual binding or lookup fingerprints are retained.
                allowed = {"response_sha256"} if value is self.data["recounts"][1] else set()
                self.assertEqual(forbidden.intersection(value), allowed)
                for obj in value.values():
                    visit(obj)
            elif isinstance(value, list):
                for obj in value:
                    visit(obj)
            elif isinstance(value, str):
                self.assertFalse(value.startswith(("/", "<")))
                self.assertNotIn("\n", value)

        visit(self.data)

    def test_negative_controls_beyond_checksum(self):
        changes = [
            (("planned", "full", "cases"), 2688, "workload"),
            (("prefixes", 1, "count"), audit.TOTAL, "prefix"),
            (("first", "feed", "sent"), 100626432000, "incomplete"),
            (("first", "store"), {}, "incomplete"),
            (("first", "resources", "oom_kill"), 1, "pressure"),
            (("first", "disk", "stop"), "disk_growth", "disk"),
            (("retry", "resources", "rss_bytes"), audit.CAP, "unavailable"),
            (("retry", "nofile_soft"), 1024, "launch"),
            (("retry", "accepted"), True, "outcome"),
            (("retry", "count"), audit.TOTAL, "backfilled"),
            (("retry", "feed", "sent"), audit.SIZE-1, "transfer"),
            (("recounts", 0, "responses"), 1, "attempts"),
            (("recounts", 1, "store", "files"), 1, "inventory"),
            (("recounts", 1, "result", "actual"), audit.TOTAL-1, "numeric count body"),
            (("recounts", 1, "result", "actual"), audit.TOTAL, "hidden"),
            (("surrogate", "comparison", "by_type", "decimal", "missing_values"), 1, "decimal"),
            (("surrogate", "comparison", "classes", "3"), 6, "class"),
            (("direct", "batches", 2, "keys"), 64, "coverage"),
            (("direct", "batches", 4, "matched"), True, "fields"),
            (("direct", "batches", 70, "raw_bytes"), 1, "ledger"),
            (("direct", "worker", "input_match"), 1, "direct outcome"),
            (("direct", "audit", "total_deficit"), 0, "audit disagreement"),
        ]
        for path, replacement, why in changes:
            with self.subTest(path=path):
                snapshot = audit.decode(audit.encode(self.data))
                parent = snapshot
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = replacement
                with self.assertRaisesRegex(ValueError, why):
                    audit.replay(snapshot)


class ClassTests(unittest.TestCase):
    def test_synthetic_aliases(self):
        # Count lost spellings per pair, without conflating distinct values
        # at the same pair or merging identical values across different pairs.
        pairs = [{"+0", "0.0", "-0.00", "1.5", "1.50"}, {"+0", "0"}]
        classes = [Counter(map(Decimal, terms)) for terms in pairs]
        histogram = Counter(n for table in classes for n in table.values())
        self.assertEqual(histogram, {2: 2, 3: 1})
        rows = sum(map(len, classes))
        loss = sum(map(len, pairs)) - rows
        self.assertEqual((rows, loss), (3, 4))
        self.assertEqual(audit.bounds(len(pairs), rows, loss), (1, 2))
        # The same numeric value can also be rewritten without any row loss.
        self.assertEqual(Decimal("+7.00"), Decimal("7"))
        self.assertEqual(audit.bounds(0, 1, 0), (0, 0))

    def test_small_allocations(self):
        # Each retained value has one, two or three source spellings.
        for n in range(1, 7):
            profiles = list(product((1, 2, 3), repeat=n))
            for k in range(1, n+1):
                outcomes = {(sum(x)-n, x.count(3)) for x in profiles if n-x.count(1) >= k}
                for loss in range(2*n+2):
                    lo, hi = audit.bounds(k, n, loss)
                    self.assertEqual(set(range(lo, hi+1)), {t for d, t in outcomes if d == loss})

    def test_global_bound_despite_equal_totals(self):
        record = audit.unpack(audit.read(audit.OUT / "receipts.json.gz"))
        groups = record["direct"]["batches"]
        # The four-group batch would require four tripletons. Transfer
        # the same number of rows from a batch with sufficient slack.
        debit = next(b for b in groups if b["input"]-b["rows"]-b["keys"] >= 4)
        groups[1]["input"] += 4
        debit["input"] -= 4
        with self.assertRaisesRegex(ValueError, "global multiplicities"):
            audit.replay(record)


class ProjectorTests(unittest.TestCase):
    def test_metadata_links(self):
        receipt = dict(http=200, bytes=180, ns=1000, content_type=audit.MIME)
        record = dict(seq=0, start=0, input=2, keys=1, rows=1, replay_match=1,
                      input_match=0, request_sha256="a"*64, response_sha256="b"*64, receipt=receipt)
        base = "worker/requests/0000."
        pins = {base+"rq": "a"*64, base+"body": "b"*64, base+"json": audit.sha(audit.encode(receipt))}
        expected = dict(index=0, input=2, keys=1, matched=1, raw_bytes=180, rows=1)
        self.assertEqual(export.batch(record, pins, 0, 0, 1), expected)
        for suffix in ("rq", "body", "json"):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, "link"):
                export.batch(record, {**pins, base+suffix: "c"*64}, 0, 0, 1)
        for key, value in (("http", 503), ("ns", 0), ("content_type", "text/plain")):
            wrong = dict(receipt, **{key: value})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "HTTP"):
                export.batch(dict(record, receipt=wrong), pins, 0, 0, 1)


if __name__ == "__main__":
    unittest.main()
