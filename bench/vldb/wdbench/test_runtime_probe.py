import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from budget_report import FIELDS, finish, validate
from worker import worker_env
from runtime_probe import LARGE, SMALL, check_spill, verify


class RuntimeProbe(unittest.TestCase):
    def test_environment_has_only_explicit_experimental_settings(self):
        inherited = dict(PATH="bin", TL_CRJ="paired", TL_CRJ_SWEEP="column", TL_REPR_LOG="old",
                         TL_MEMORY_LOG="old", TL_MEMORY_SPILL_ROWS="999", TL_FACTOR_COUNT="off",
                         TL_FACTOR_LIFETIME="tracked", TL_FACTOR_ROOTS="stats", TL_REPR_FUTURE="old", TRIPLELIGHT_TRACE_PLAN="1")
        with patch.dict(os.environ, inherited, clear=True):
            self.assertEqual(worker_env(SimpleNamespace()), {"PATH": "bin"})
            probe = SimpleNamespace(repr_intersect="cursor", trace_plan=True, repr_log=Path("plan"),
                                    factor_count="factor", factor_lifetime="tracked",
                                    memory_log=Path("budget"), memory_spill_rows=0)
            diagnostics = dict(PATH="bin", TL_MEMORY_LOG="budget", TL_MEMORY_SPILL_ROWS="0",
                               TL_REPR_LOG="plan", TL_REPR_INTERSECT="cursor", TRIPLELIGHT_TRACE_PLAN="1",
                               TL_FACTOR_COUNT="factor", TL_FACTOR_LIFETIME="tracked")
            self.assertEqual(worker_env(probe), diagnostics)
            for selector in ("cursor", "packed", "auto", "adaptive", "calibrated", "cardinality"):
                self.assertEqual(worker_env(SimpleNamespace(repr_intersect=selector)),
                                 dict(PATH="bin", TL_REPR_INTERSECT=selector))
            for estimate in ("directory", "stats"):
                self.assertEqual(worker_env(SimpleNamespace(factor_count="auto", factor_roots=estimate)),
                                 dict(PATH="bin", TL_FACTOR_COUNT="auto", TL_FACTOR_ROOTS=estimate))
            probe.crj, probe.factor = "meeting", "cells"
            for sweep in ("row", "column", "auto"):
                probe.sweep = sweep
                self.assertEqual(worker_env(probe), dict(diagnostics, TL_CRJ="meeting",
                                                         TL_CRJ_FACTOR="cells", TL_CRJ_SWEEP=sweep))

    def test_bound_membership_is_explicit_even_without_a_crj_scheduler(self):
        with patch.dict(os.environ, dict(TL_CRJ_SELECT="bound"), clear=True):
            self.assertEqual(worker_env(SimpleNamespace()), {})
            self.assertEqual(worker_env(SimpleNamespace(crj_select="bound")),
                             {"TL_CRJ_SELECT": "bound"})
            self.assertEqual(worker_env(SimpleNamespace(crj_select="bound", crj="slot4")),
                             {"TL_CRJ_SELECT": "bound", "TL_CRJ": "slot4"})
            for bad in ("", "all", "off", True, 1):
                with self.assertRaises(ValueError):
                    worker_env(SimpleNamespace(crj_select=bad))

    def test_malformed_probe_options_are_rejected(self):
        for kwargs in (dict(memory_spill_rows=4), dict(memory_log="x", memory_spill_rows=-1),
                       dict(memory_log="x", memory_spill_rows=True), dict(repr_intersect="typo"),
                       dict(factor_lifetime="typo"), dict(factor_count="typo"), dict(factor_roots="typo"),
                       dict(sweep="typo")):
            with self.assertRaises(ValueError):
                worker_env(SimpleNamespace(**kwargs))

    def test_no_partial_or_stale_budget_snapshot(self):
        record = dict.fromkeys(FIELDS, 0)
        record.update(v=1, request=2, limit_bytes=1 << 20, force_rows=0, saturated=False,
                      admitted_bytes=128, peak_reserved_bytes=128, unwound_bytes=16,
                      spill_bytes=71, peak_spill_bytes=48, aborted_spill_bytes=12)
        validate(record, 2, 1, 0)
        for change in (dict(request=1), dict(peak_reserved_bytes=200), dict(live_spill_bytes=1),
                       dict(aborted_spill_bytes=72), dict(unwound_bytes=129), dict(reserved_bytes=1),
                       dict(refusals=1), dict(materialized_rows=1), dict(saturated=True),
                       dict(flat_bytes=7), dict(force_rows=False), dict(unknown_field=0)):
            with self.assertRaises(ValueError):
                validate(record | change, 2, 1, 0)

    def test_spill_accounting_matches_the_planted_record_widths(self):
        for case, failed, force, size in (
            ("wide", True, False, LARGE*40), ("wide", False, True, LARGE*40),
            ("wide", False, False, 0), ("counts", False, True, 0), ("order", False, True, SMALL*24)
        ):
            row = dict(spill_bytes=size, aborted_spill_bytes=size if failed else 0, peak_spill_bytes=size)
            check_spill(row, case, failed, force)
            for field in row:
                with self.assertRaises(ValueError):
                    check_spill(row | {field: row[field] + 8}, case, failed, force)

    def test_diagnostic_eof_precedes_process_reap(self):
        proc = Mock()
        proc.wait.side_effect = lambda timeout: 0 if proc.stdin.close.called else 1
        finish(SimpleNamespace(proc=proc))
        proc.stdin.close.assert_called_once()
        proc.wait.assert_called_once_with(timeout=10)
        for child in (None, Mock()):
            with self.assertRaises(ValueError):
                finish(SimpleNamespace(proc=child))

    def test_repeated_trial_preserves_outcomes_and_spill_sizes(self):
        root = Path(__file__).resolve().parents[2] / "results/runtime-accounting"
        first = json.loads((root / "receipt.json").read_bytes())
        header, *rows = map(json.loads, (root / "repeat.jsonl").read_bytes().splitlines())
        for key, value in header.items():
            self.assertEqual(first[key], value)
        repeated = dict(header, runs=[])
        samples = iter(rows)
        for run in first["runs"]:
            arm = {k: run[k] for k in ("mode", "memory_mib")}
            trial = []
            for old in run["samples"]:
                row = next(samples)
                self.assertEqual({k: row.pop(k) for k in arm}, arm)
                trial.append(row)
                self.assertEqual({k: old[k] for k in old if k != "memory"},
                                 {k: row[k] for k in row if k != "memory"})
            repeated["runs"].append(dict(arm, samples=trial))
        self.assertIsNone(next(samples, None))
        verify(repeated)
