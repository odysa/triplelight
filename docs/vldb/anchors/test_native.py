"""Refuse mismatched anchors, partial shutdowns and unwitnessed route changes."""

from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import calibrate, comparison, controls, fixture, native, runner, scope, terms, trials
from audit_pack import STORE, parse
from budget_report import FIELDS
from factor_diagnostic import encoded, write
from factor_panel import expected_document
from prepare import digest
from run import TRIPLES


def sample():
    job = scope.Case(b"SELECT * WHERE { ?x <urn:p> ?y }", ("x", "y"), "eligible", 4, None)
    body = dict(head=dict(vars=["y", "x"]), results=dict(bindings=[
        dict(x=fixture.uri("m"), y=fixture.uri(name)) for name in "nnnt"]))
    return job, body


def marker():
    return (comparison.TRACE + b"patterns=0 in=1 out=4 us=1 consumer=select components=2 leaves=0 "
            b"passes=2 keys=4 links=3 witnesses=4 counts=12 leaf_ids=0 cells=8 bits=3 outcome=accepted")


class Check(unittest.TestCase):
    def test_generated_coverage(self):
        raw = (runner.OUTPUT / "controls-arq.json").read_bytes()
        data = parse(raw)
        checks = list(calibrate.questions())
        self.assertEqual(len(checks), data["attempts"])
        self.assertEqual(data["graph"], digest(fixture.graph()))
        self.assertEqual(data["order"], digest(b"".join(q.query + b"\n" for _, q, _ in checks)))
        self.assertEqual(data["oracle"], digest(encoded([s or q.size for _, q, s in checks])))
        self.assertEqual(data["checks"], Counter("scalar" if q.scalar else s["status"] for _, q, s in checks))
        self.assertEqual(data["failures"], [])
        cases = list(controls.generated())
        self.assertEqual(len({item.label for item in cases}), 22)
        self.assertEqual(len(list(scope.order([item.request for item in cases]))), 76)
        with self.assertRaises(ValueError):
            calibrate.check(b"ready 12\nok 0 4 9\n{}")

    def test_isolated_settings(self):
        with patch.dict("os.environ", {"TL_FACTOR_ANCHORS": "product", "TRIPLELIGHT_FOO": "1"}):
            off, budget = trials.settings("off", None)
            probe, second = trials.settings("product", None)
        self.assertEqual(probe.pop("TL_FACTOR_ANCHORS"), "product")
        self.assertEqual(probe, off)
        self.assertNotIn("TRIPLELIGHT_FOO", off)
        self.assertEqual((budget, second), (scope.BUDGET, scope.BUDGET))
        self.assertEqual(off["RAYON_NUM_THREADS"], "1")
        with self.assertRaises(ValueError):
            trials.settings("unrecognized", None)

    def test_typed_and_lengths(self):
        query, body = sample()
        bag = body["results"]["bindings"]
        oracle = terms.normalized(query.names, bag)
        direct = replace(query, expected=oracle["sha256"])
        self.assertEqual(comparison.compare(direct, 4, encoded(body)), "typed")
        self.assertEqual(comparison.compare(query, 4, encoded(body)), "length")
        self.assertEqual(comparison.compare(query, 4, encoded(body), oracle), "hdt_typed")
        self.assertEqual(comparison.compare(query, 3, encoded(body)), "malformed")
        bag[0] = bag[-1]
        self.assertEqual(comparison.compare(direct, 4, encoded(body)), "wrong_bag")
        self.assertEqual(comparison.compare(query, 4, encoded(body), oracle), "wrong_bag")
        bag.pop()
        self.assertEqual(comparison.compare(direct, 3, encoded(body)), "wrong_length")
        del bag[0]["x"]
        self.assertEqual(comparison.compare(direct, 3, encoded(body)), "malformed")
        self.assertEqual(comparison.compare(direct, 4, b'{"head": {}, "head": {}}'), "malformed")

    def test_count_strict_lexical(self):
        job = replace(sample()[0], scalar=True, size=2**95)
        body = expected_document(job.size)
        self.assertEqual(comparison.compare(job, 1, encoded(body)), "scalar")
        body["results"]["bindings"][0]["n"]["value"] = "0" + str(job.size)
        self.assertEqual(comparison.compare(job, 1, encoded(body)), "wrong_scalar")
        self.assertEqual(comparison.compare(job, 1, encoded(expected_document(job.size + 1))), "wrong_scalar")

    def test_terminal_scope_and_work(self):
        line = marker()
        query = sample()[0]
        self.assertEqual(comparison.route(line, query, "product")[0], "accepted")
        self.assertEqual(comparison.route(line, query, "off")[0], "unexpected_activation")
        self.assertEqual(comparison.route(b"", query, "product")[0], "unconfirmed")
        self.assertEqual(comparison.route(line, replace(query, family="control"), "product")[0],
                         "unexpected_activation")
        denied = line.replace(b"accepted", b"budget")
        self.assertEqual(comparison.route(denied, query, "product")[0], "partial")
        self.assertEqual(comparison.route(denied.replace(b"out=4", b"out=0"), query, "product")[0], "budget")
        for key in (b"out=4", b"cells=8", b"bits=3", b"passes=2", b"leaf_ids=0"):
            self.assertEqual(comparison.route(line.replace(key, key[:-1] + b"1"), query, "product")[0], "invalid_work")
        scalar = line.replace(b"select", b"count").replace(b"out=4", b"out=1")
        self.assertEqual(comparison.route(scalar, query, "product")[0], "wrong_consumer")
        scalar = scalar.replace(b"passes=2", b"passes=1").replace(b"cells=8", b"cells=0")
        self.assertEqual(comparison.route(scalar, replace(query, scalar=True), "product")[0], "accepted")
        self.assertEqual(comparison.route(line + b"\n" + line, query, "product")[0], "invalid_trace")


def refusal(private, schedule, statuses):
    write(private / "schedule.json", schedule)
    checksum = []
    for i, ((mode, query), status) in enumerate(zip(scope.order([sample()[0]]), statuses, strict=True)):
        folder = private / f"{i:03}"
        folder.mkdir()
        record = dict(mode=mode, query=digest(query.query), reply=dict(status=status))
        write(folder / "raw.json", record)
        checksum.append(trials.stamp(folder, record))
    write(private / "complete.json", dict(schedule=digest(encoded(schedule)), states=Counter(statuses),
          worker=dict(revision=schedule["worker"], sha256="0" * 64), source=dict(manifest=STORE, triples=TRIPLES),
          responses=digest(encoded(checksum))))


class Closure(unittest.TestCase):
    def test_skips_are_retained_and_receipts_are_bound(self):
        schedule = dict(worker="0" * 40, attempts=4)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            refusal(root, schedule, ["window"] * 4)
            result = native.review(root, schedule, [sample()[0]], {})
            self.assertEqual(result["capture"]["states"], {"window": 4})
            for group in ("eligible", "mirrors"):
                self.assertEqual(result["comparisons"][group]["evidence"], {"skipped to skipped": 1})
            (root / "001/trace").touch()
            with self.assertRaises(ValueError):
                native.review(root, schedule, [sample()[0]], {})
        with TemporaryDirectory() as tmp:
            refusal(Path(tmp), schedule, ["space", "space", "window", "window"])
            with self.assertRaises(ValueError):
                native.review(Path(tmp), schedule, [sample()[0]], {})

    def test_oversize_and_failed_shutdown(self):
        job, body = sample()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "trace").write_bytes(marker())
            ledger = {k: 0 for k in FIELDS}
            ledger.update(v=1, request=1, limit_bytes=128 << 20, force_rows=None, saturated=False)
            (root / "budget-1").write_bytes(encoded(ledger).replace(b"\n", b""))
            record = dict(query=digest(job.query), mode="product", samples=[None, [3, 4]], body=None,
                          reply=dict(status="oversized_bytes", id_rows=4), shutdown="complete")
            row = comparison.score(root, record, job, "product")
            self.assertEqual(row["check"], "length")
            self.assertEqual(comparison.aggregate([row])["peak_rss"], 3)
            record["reply"]["id_rows"] += 1
            self.assertEqual(comparison.score(root, record, job, "product")["check"], "wrong_length")
            record.update(reply=dict(status="ok", id_rows=4), body=encoded(body).hex(), shutdown="failed")
            row = comparison.score(root, record, job, "product")
            self.assertEqual((row["check"], row["provisional"]), ("unclean", "length"))
