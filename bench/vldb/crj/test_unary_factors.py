import copy
import io
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

from ..run_queries import canonical
from .unary_factors import (
    COLUMNS, CONTROLS, MIXED, SHORT, attempt, check_trace, panel, physical_order, read_reply, schedule, verify, wide_bag,
)


def body(rows):
    return json.dumps({"head": {"vars": ["b", "a"]}, "results": {"bindings": rows}},
                      separators=(",", ":")).encode()


class UnaryFactors(unittest.TestCase):
    def test_plan_and_controls(self):
        expected = list(schedule())
        self.assertEqual(38, len(expected))
        self.assertEqual(3, len(physical_order()))
        self.assertEqual(set(panel()["answers"]), {SHORT, MIXED, *CONTROLS})
        groups = {}
        for cell in expected:
            key = (cell["case"], cell["budget_mib"], cell["limits"])
            groups.setdefault(key, []).append((cell["mirror"], cell["arm"]))
        self.assertEqual(9, len(groups))
        for (case, _, _), actual in groups.items():
            arms = ["unset", "point", "both"] if case == SHORT else ["unset", "both"]
            self.assertEqual(actual, [(0, k) for k in arms] + [(1, k) for k in reversed(arms)])

    def test_single_blank_matches_canonical_with_sorted_names_typed_duplicates_and_unicode(self):
        iri = dict(type="uri", value="urn:α")
        value = {"type": "literal", "xml:lang": "pt", "value": "sim"}
        blank = dict(type="bnode", value="private")
        rows = [dict(a=iri, b=value), dict(a=blank, b=iri), dict(a=iri, b=value)]
        normalized = copy.deepcopy(rows)
        normalized[1]["a"]["value"] = "b0"
        answer = canonical(body(normalized), False)
        for order in (rows, rows[::-1]):
            self.assertEqual(wide_bag(body(order), {"a", "b"}, 3),
                             dict(status="ok", blank_cells=1, typed=answer))
        self.assertNotEqual(answer, canonical(body(normalized[1:]), False))

    def test_incomplete_or_ambiguous_wide_body_rejected(self):
        iri = dict(type="uri", value="urn:b")
        blank = dict(type="bnode", value="b1")
        row = dict(a=iri, b=blank)
        data = body([row])
        for malformed in (data[:-1], data+b"!", body([dict(a=iri)]), body([dict(a=iri, b=iri)]),
                          body([dict(a=blank, b=blank)]), body([dict(a=iri, b=blank | {"value": ""})]),
                          body([dict(a=iri | {"datatype": "x"}, b=blank)]),
                          data.replace(b'"a":{', b'"a":{},"a":{'), body([row, row])):
            with self.assertRaises(ValueError):
                wide_bag(malformed, {"a", "b"}, 1)
        with self.assertRaises(ValueError):
            wide_bag(data, {"x", "y"}, 1)

    def test_output_threshold_never_becomes_an_answer(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "wdbench"), *sys.path]):
            for status, count in (("oversized_rows", 1193507), ("oversized_bytes", 3)):
                frame = f"ready 64\n{status} 100 {count} 0\n".encode()
                result = read_reply(io.BytesIO(frame), SimpleNamespace(), 64, "standard")
                self.assertEqual(result, dict(status=status, observed_rows=count))
                with self.assertRaises(ValueError):
                    read_reply(io.BytesIO(frame+b"extra"), None, 64, "standard")
                with self.assertRaises(ValueError):
                    read_reply(io.BytesIO(frame.replace(str(count).encode(), b"800000" if count == 3 else b"3")),
                               None, 64, "standard")

    def test_only_nonnegative_aggregate_counters_leave_the_worker(self):
        inverse = dict(v=1, strategy="path-factor", rows=5, branches=2, survivors=3, preimage=3,
                       source_keys=2, side=1, side_first=True)
        point = dict(v=1, strategy="path-factor", rows=5, branches=2, survivors=3, support=1,
                     support_probes=1, slots=32, calls=4, hits=2, terminal_tests=2)
        for entry in (inverse, point, dict(v=1, strategy="path-factor-decline", rows=0)):
            check_trace([entry])
            for forbidden in (dict(elapsed_ns=10), dict(id=1), dict(v=True), dict(rows=-1)):
                with self.assertRaises(ValueError):
                    check_trace([entry | forbidden])
        for bad in (inverse | dict(source_keys=4), inverse | dict(side=2), point | dict(hits=5)):
            with self.assertRaises(ValueError):
                check_trace([bad])

    def test_isolated_worker_keeps_failures_and_strips_private_fields(self):
        worker_dir = Path(__file__).resolve().parents[1] / "wdbench"
        case = SimpleNamespace(query=b"SELECT * WHERE {}", variables={"a", "b"})
        meta = panel()
        binding = body([dict(a=dict(type="uri", value="urn:a"), b=dict(type="uri", value="urn:b"))])
        trial = next(schedule())

        def execute(command, *, env, input, stdout, stderr, timeout):
            self.assertEqual(command[2:], ["1024", "60", "1024", "100000", "33554432"])
            self.assertNotIn("TL_FACTOR_PATH", env)
            self.assertEqual(("bound", "2"), (env["TL_CRJ_SELECT"], env["RAYON_NUM_THREADS"]))
            self.assertEqual(input, case.query+b"\n")
            self.assertEqual(timeout, 75)
            ledger = dict.fromkeys(COLUMNS, 0)
            ledger.update(v=1, request=1, limit_bytes=1024 << 20, force_rows=None, saturated=False)
            Path(env["TL_MEMORY_LOG"]).write_text(json.dumps(ledger))
            stdout.write(f'ready {meta["expected_triples"]}\nok 777 1 {len(binding)}\n'.encode() + binding)
            stderr.write(b"private")
            return SimpleNamespace(returncode=0)

        with tempfile.TemporaryDirectory() as d, patch.object(sys, "path", [str(worker_dir), *sys.path]):
            with patch.dict(os.environ, TL_FACTOR_PATH="bag"), patch("subprocess.run", side_effect=execute):
                result = attempt("store", "worker", case, Path(d)/"one", trial, meta)
            self.assertEqual(result["typed"], canonical(binding, False))
            self.assertEqual(result["trace"], [])
            self.assertEqual(result["leftovers"], 0)
            self.assertNotIn("private", json.dumps(result))
            with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("worker", 75)):
                failed = attempt("store", "worker", case, Path(d)/"two", trial, meta)
            self.assertEqual(failed["status"], "supervisor_timeout")
            self.assertNotIn("typed", failed)
            self.assertIsNone(failed["ledger"])

    def test_verify_requires_complete_mirrors_and_ledger(self):
        meta = panel() | dict(revision="a"*40, worker="b"*64)
        rows = []
        for cell in schedule():
            ledger = dict.fromkeys(COLUMNS, 0)
            ledger.update(v=1, request=1, limit_bytes=cell["budget_mib"] << 20, force_rows=None, saturated=False)
            rows.append(cell | dict(ledger=[ledger[k] for k in COLUMNS], status="timeout",
                                    exit=0, leftovers=0, trace=[]))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "receipt"

            def check(series):
                path.write_text("\n".join(json.dumps(item) for item in [meta, *series]))
                return verify(path)

            self.assertEqual(check(rows), rows)
            for bad in (rows[:-1], rows[::-1], [rows[0] | dict(ledger=None), *rows[1:]],
                        [rows[0] | dict(status="ok", typed=[1, "x"], ordered="b"*64), *rows[1:]],
                        [rows[0] | dict(elapsed_ns=1), *rows[1:]]):
                with self.assertRaises(ValueError):
                    check(bad)
