"""Offline fixtures invented for this harness. No WDBench files required."""
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import prepare
import run
import worker


def body(names, rows):
    return json.dumps({"head": {"vars": names}, "results": {"bindings": rows}}).encode()


def iri(value):
    return {"type": "uri", "value": "urn:" + value}


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "Queries").mkdir()

    def patterns(self, *rows):
        data = b"".join(str(i).encode() + b"," + line + b"\n" for i, line in enumerate(rows, 1))
        path = self.root / "Queries/fixture.txt"
        path.write_bytes(data)
        patcher = patch.dict(prepare.FILES, {"fixture": (len(rows), prepare.digest(data))}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        return path


class Protocol(Fixture):
    def test_original_and_derived_results_are_distinguished(self):
        receipt = dict(run.graph(False), source_commit="pinned", query_sha256={})
        ref = self.root / "reference.json"
        data = dict(dataset=run.DATASET, source_commit="pinned", answers={})
        ref.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "checksum"):
            run.reference(ref, receipt)
        data["hdt_sha256"] = receipt["source_hdt_sha256"]
        ref.write_text(json.dumps(data))
        run.reference(ref, receipt)
        self.assertTrue(receipt["cross_variant"])
        data.update(graph_variant=receipt["graph_variant"])
        ref.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "mapping"):
            run.reference(ref, receipt)
        data.update(mapping_sha256=receipt["mapping_sha256"])
        ref.write_text(json.dumps(data))
        run.reference(ref, receipt)
        self.assertFalse(receipt["cross_variant"])

    def test_gate_preserves_input_and_checks_bytes(self):
        source = [b" ?x1 <urn:p," + str(i).encode() + b"> ?x2 .  " for i in range(8)]
        path = self.patterns(*source)
        all_cases = prepare.cases(self.root, "full")
        self.assertEqual(prepare.cases(self.root, "gate"), all_cases[:6])
        self.assertEqual(len(all_cases), 8)
        for case in all_cases:
            self.assertEqual(case.query, b"SELECT * WHERE { " + source[case.number - 1] + b" }")
            self.assertEqual(case.variables, {"x1", "x2"})
        self.assertNotIn("urn:p", json.dumps(prepare.manifest(all_cases, "full")))
        path.write_bytes(path.read_bytes().rstrip())
        with self.assertRaises(ValueError):
            prepare.cases(self.root, "gate")

    def test_bags_keep_types_multiplicity_and_unbound_positions(self):
        def checked(rows):
            return run.check_body(body(["a", "z"], rows), {"z", "a"}, 3, len(rows))["typed"]

        item = {"a": iri("a")}
        other = {"z": iri("a")}
        self.assertEqual(checked([item, item, other]), checked([other, item, item]))
        self.assertNotEqual(checked([item, item]), checked([item, other]))
        self.assertNotEqual(checked([item]), checked([{"a": {"type": "literal", "value": "urn:a"}}]))
        zero = run.check_body(body([], []), set(), 3, 0)
        one = run.check_body(body([], [{}]), set(), 3, 1)
        self.assertNotEqual(zero["typed"], one["typed"])

    def test_unverified_results_do_not_acquire_a_digest(self):
        cases = [
            (body(["x"], [{"x": {"type": "bnode", "value": "b"}}]), "unsupported_bnode"),
            (body(["x"], [{"x": {"type": "uri"}}]), "invalid_answer"),
            (body(["x"], [{"other": iri("a")}]), "invalid_answer"),
            (body(["x"], [{}, {}]), "oversized_rows"),
            (body(["x"], [{}])[:-1], "invalid_answer"),
            (body(["x", "x"], []), "invalid_answer"),
        ]
        for wire, status in cases:
            result = run.check_body(wire, {"x"}, 1, None)
            self.assertEqual(result["status"], status)
            self.assertNotIn("typed", result)
        self.assertEqual(run.check_body(body(["x"], []), {"x"}, 1, 1), {"status": "invalid_answer"})

    def test_truncated_and_oversized_http_bodies(self):
        for cap, expected in [(1, worker.Oversized), (8192, EOFError)]:
            socket = SimpleNamespace(makefile=lambda _: io.BytesIO(
                b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\n{}"))
            response = http.client.HTTPResponse(socket)
            response.begin()
            with patch("worker.http.client.HTTPConnection") as connect:
                connect.return_value.getresponse.return_value = response
                with self.assertRaises(expected):
                    worker.post(80, b"request", cap, 1)
                connect.return_value.close.assert_called_once()
        self.assertEqual(worker.http_status(501, b"detail"), "unsupported")
        self.assertEqual(worker.http_status(503, b"query timed out"), "timeout")
        self.assertEqual(worker.http_status(503, b"query needs more memory than its budget: ..."), "memory_limit")

    def test_owned_handshake_and_counts_do_not_leak_into_id_clocks(self):
        args = SimpleNamespace(timeout=1, grace=1, store=self.root, cache_mb=1,
                               memory_mb=1, max_rows=3, max_bytes=10)
        with worker.session("owned", "own", args) as owned, worker.session("ids", "id", args) as ids:
            self.assertEqual(owned.pipe_command(), ["own", "owned-v1", *ids.pipe_command()[1:]])
            self.assertEqual(ids.pipe_command()[1], self.root)
        proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(
            b"oversized_rows 18 4 0\noversized_bytes 12 3 0\nok 14 1 2\n{}"))
        for expected, rows, ns in [("oversized_rows", 4, 18), ("oversized_bytes", 3, 12), ("ok", 1, 14)]:
            result, raw = worker.embedded(proc, b"select", 10, "owned")
            self.assertEqual(result, dict(status=expected, owned_ns=ns, owned_rows=rows))
            self.assertEqual(raw, b"{}" if expected == "ok" else None)
        self.assertEqual(proc.stdin.getvalue(), b"select\n"*3)

    def test_aborted_pipe_restarts_and_is_reaped(self):
        binary = self.root / "fake"
        binary.write_text(f"""#!{sys.executable}
import pathlib, sys, time
print("ready 1", flush=True)
sys.stdin.readline()
if not pathlib.Path(sys.argv[1]).exists():
    pathlib.Path(sys.argv[1]).touch()
    time.sleep(10)
print("unsupported 12 0 0", flush=True)
""")
        binary.chmod(0o700)
        args = SimpleNamespace(timeout=.1, grace=.1, startup_timeout=5, expected_triples=1,
                               memory_mb=1, cache_mb=1, store=self.root / "marker", max_bytes=5, max_rows=1)
        with worker.session("ids", binary, args) as current:
            first, _ = current.ask(b"first")
            self.assertEqual(first["status"], "client_timeout")
            self.assertIsNone(current.proc)
            second, _ = current.ask(b"second")
            self.assertEqual((second["status"], second["start"]), ("unsupported", 2))
            child = current.proc
        self.assertIsNotNone(child.returncode)


@unittest.skipUnless(os.getenv("WDBENCH_HTTP") and os.getenv("WDBENCH_IDS"), "provide release binaries")
class Engines(Fixture):
    def setUp(self):
        super().setUp()
        path = self.root / "input.nt"
        path.write_text('<urn:a> <urn:p> <urn:b> .\n<urn:a> <urn:p> <urn:c> .\n<urn:b> <urn:q> "foo"@en .\n')
        self.base = self.root / "base"
        subprocess.run([os.environ["WDBENCH_HTTP"], "build-disk", path, self.base, "--build-external"],
                       check=True, capture_output=True, timeout=60)
        self.patterns(b"?x1 <urn:p> ?x2 .", b"<urn:a> <urn:p> <urn:b> .", b"<urn:a> <urn:p>+ ?x1 .",
                      b"?x1 <urn:p> ?x2 . OPTIONAL { ?x2 <urn:q> ?x3 }")

    def collect(self, output, *extra):
        target = self.root / output
        arguments = [str(self.root), str(self.base), str(target), "--http", os.environ["WDBENCH_HTTP"],
                     "--ids", os.environ["WDBENCH_IDS"], "--fixture-triples", "3", "--cache-mb", "16", *extra]
        with contextlib.redirect_stdout(io.StringIO()):
            code = run.main(arguments)
        for path in target.iterdir():
            self.assertNotIn("urn:", path.read_text())
            self.assertNotIn("SELECT", path.read_text())
        return code, json.loads((target / "coverage.json").read_text())["all"]

    def test_reference_gate_and_wrong_answer(self):
        frozen = prepare.manifest(prepare.cases(self.root, "gate"), "gate")
        rows = [{"x1": iri("a"), "x2": iri(v)} for v in ("b", "c")]
        extra = {"x3": {"type": "literal", "value": "foo", "xml:lang": "en"}}
        expected = [
            body(["x1", "x2"], rows),
            body([], [{}]),
            body(["x1"], [{"x1": iri("b")}, {"x1": iri("c")}]),
            body(["x1", "x2", "x3"], [rows[0] | extra, rows[1]]),
        ]
        frozen.update(dataset="fixture", answers={
            f"fixture/{i}": run.canonical(raw, False) for i, raw in enumerate(expected, 1)
        })
        ref = self.root / "ref.json"
        ref.write_text(json.dumps(frozen))
        code, totals = self.collect("checked", "--reference", str(ref), "--require-complete")
        self.assertEqual(code, 0)
        self.assertEqual(totals["cross_mode.agree"], 4)
        self.assertEqual(totals["http.reference.match"], 4)
        self.assertEqual(totals["ids.reference.match"], 4)
        frozen["answers"]["fixture/2"][1] = "0" * 64
        ref.write_text(json.dumps(frozen))
        code, totals = self.collect("wrong", "--reference", str(ref))
        self.assertEqual(code, 1)
        self.assertEqual(totals["http.reference.mismatch"], 1)
        self.assertEqual(totals["ids.reference.mismatch"], 1)

    def test_budgets_never_turn_into_partial_success(self):
        for key, option, count in [("rows", "--max-rows", 3), ("bytes", "--max-bytes", 4)]:
            code, totals = self.collect(key, option, "1", "--require-complete")
            self.assertEqual(code, 2)
            for mode in ("http", "ids"):
                self.assertEqual(totals[f"{mode}.oversized_{key}"], count)
            self.assertEqual(totals["cross_mode.incomplete"], count)


if __name__ == "__main__":
    unittest.main()
