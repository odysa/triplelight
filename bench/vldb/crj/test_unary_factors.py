from collections import Counter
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
from ..wdbench.prepare import digest
from .unary_factors import (
    COLUMNS, CONTROLS, MIXED, PREDICTED_PEAK, SHORT, attempt, check_trace, panel, physical_order,
    read_reply, schedule, verify, wide_bag,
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

    def test_published_path_panel_preserves_failed_and_wide_attempts(self):
        receipt = Path(__file__).resolve().parents[2] / "results/vldb-bound-selection/unary.jsonl"
        self.assertEqual(digest(receipt.read_bytes()),
                         "61c5267b07b09cc1e50efbd19a08ad528229933e0e84f5996b8acb5b58625b9d")
        rows = verify(receipt)
        self.assertEqual(Counter(r["status"] for r in rows),
                         dict(ok=23, memory_limit=10, oversized_rows=4, timeout=1))
        self.assertEqual([r["status"] for r in rows if r["arm"] == "point"], ["ok", "timeout"])
        peaks = COLUMNS.index("peak_reserved_bytes")
        for r in rows:
            if r["case"] == SHORT and r["arm"] == "both":
                self.assertEqual(r["ledger"][peaks], 16384*24 + 8 + 24 + 15953*48)
                event, = r["trace"]
                self.assertEqual((event["preimage"], event["source_keys"], event["rows"]-event["survivors"]),
                                 (14040, 14027, 36))
            if r["case"] == MIXED and r["arm"] == "both":
                self.assertEqual(r["ledger"][peaks], 2097152*16 + 2*65536 + 3*1187285*40)
                event, = r["trace"]
                self.assertEqual(event["rows"]-event["survivors"], 6222)
            if r["case"] == "c2rpqs/272" and r["budget_mib"] in (4, 16):
                self.assertEqual(r["status"], "ok" if r["arm"] == "both" else "memory_limit")
            if r["case"] == "paths/510":
                self.assertEqual(r["trace"], [])

    def test_historical_denominator_includes_timeout_and_oversized_oracles(self):
        folder = Path(__file__).resolve().parents[2] / "results/vldb-wave75"
        raw = (folder/"sweep7-ids.json").read_bytes()
        self.assertEqual(digest(raw), "e94e18de5e54574ff9538835a9b4904e7aa6aef91023b6009576c5caa356967c")
        ids = json.loads(raw)
        jena = json.loads((folder/"derived.json").read_bytes())
        for field in ("graph", "manifest_sha256", "hdt_sha256", "mapping_sha256", "limits"):
            self.assertEqual(ids[field], jena[field])
        trials = {k: v for k, v in ids["modes"]["ids"]["outcomes"].items()
                  if k.startswith(("paths/", "c2rpqs/"))}
        self.assertEqual(len(trials), 1199)
        failed = {k: v for k, v in trials.items() if v in ("memory_limit", "timeout")}
        self.assertEqual(Counter(failed.values()), dict(memory_limit=147, timeout=5))
        self.assertEqual(Counter(jena["modes"]["jena"]["outcomes"][k] for k in failed),
                         dict(oversized_rows=62, oversized_bytes=11, client_timeout=53, timeout=26))
        self.assertEqual(failed.keys() & panel()["answers"].keys(), {SHORT, MIXED})

    def test_followup_adds_only_the_two_mirrored_wide_cells(self):
        rows = list(schedule(True))
        self.assertEqual([r["arm"] for r in rows], ["both", "compact", "compact", "both"]*2)
        self.assertEqual([r["budget_mib"] for r in rows], [1024]*4+[96]*4)
        self.assertTrue(all(r["case"] == MIXED and r["limits"] == "wide" for r in rows))
        point = dict(v=1, strategy="path-factor", rows=5, branches=2, survivors=3, support=1,
                     support_probes=1, slots=32, calls=4, hits=2, terminal_tests=2)
        for choice in (dict(exception_keys=0), dict(exception_keys=4), dict(exception_refused=True)):
            check_trace([point | choice])
        for invalid in (dict(exception_keys=5), dict(exception_keys=-1), dict(exception_refused=False),
                        dict(exception_keys=3, exception_refused=True)):
            with self.assertRaises(ValueError):
                check_trace([point | invalid])

    def test_adjacent_mib_prediction_is_fixed_before_opening_either_cell(self):
        rows = list(schedule(boundary=True))
        self.assertEqual([r["budget_mib"] for r in rows], [78, 77, 77, 78])
        self.assertEqual([r["mirror"] for r in rows], [0, 0, 1, 1])
        self.assertTrue(all(r["case"] == MIXED and r["limits"] == "wide"
                            and r["arm"] == "compact" for r in rows))
        self.assertEqual(PREDICTED_PEAK, 81425784)
        self.assertLess(77 << 20, PREDICTED_PEAK)
        self.assertGreater(78 << 20, PREDICTED_PEAK)
        with self.assertRaises(ValueError):
            list(schedule(compact=True, boundary=True))

    def test_compact_release_and_boundary_share_one_binary_and_the_old_physical_order(self):
        folder = Path(__file__).resolve().parents[2] / "results/vldb-bound-selection"
        first = folder/"compact.jsonl"
        tight = folder/"boundary.jsonl"
        self.assertEqual(digest(first.read_bytes()),
                         "12cb8a3b873d9782f44c747bd6da7db23283952f63735c382d3ede58ca1c48bc")
        self.assertEqual(digest(tight.read_bytes()),
                         "b99fde387447da3c6ac5b2633e379bc5dbd8a75e246326957809ef642ac5d3d1")
        starts = [json.loads(p.read_bytes().splitlines()[0]) for p in (first, tight)]
        self.assertEqual(starts[0], {k: v for k, v in starts[1].items() if k != "predicted_peak"})
        previous = [r for r in verify(folder/"unary.jsonl") if r["case"] == MIXED
                    and r["arm"] == "both" and r["limits"] == "wide"]
        full, boundary = verify(first), verify(tight)
        self.assertEqual([r for r in full if r["arm"] == "both" and r["budget_mib"] == 1024], previous)
        self.assertEqual([r["status"] for r in boundary], ["ok", "memory_limit", "memory_limit", "ok"])
        self.assertEqual([r["status"] for r in full[4:]], ["memory_limit", "ok", "ok", "memory_limit"])
        success = []
        for r in full+boundary:
            ledger = dict(zip(COLUMNS, r["ledger"]))
            self.assertEqual(ledger["spill_bytes"], 0)
            event, = r["trace"]
            if r["status"] == "memory_limit":
                self.assertEqual(event, dict(v=1, strategy="path-factor-decline", rows=0))
                self.assertEqual(ledger["peak_reserved_bytes"], ledger["limit_bytes"])
                self.assertNotIn("typed", r)
            elif r["arm"] == "compact":
                self.assertEqual((event["support"], event["support_probes"], event["exception_keys"]),
                                 (8074, 115858, 4715))
                self.assertEqual((event["calls"], event["terminal_tests"]), (1805530, 3548452))
                self.assertEqual((event["survivors"], event["rows"]), (1187285, 1193507))
                self.assertEqual(ledger.pop("limit_bytes"), r["budget_mib"] << 20)
                self.assertEqual(ledger["peak_reserved_bytes"], PREDICTED_PEAK)
                success.append((event, ledger))
        self.assertEqual(len(success), 6)
        self.assertTrue(all(item == success[0] for item in success))
