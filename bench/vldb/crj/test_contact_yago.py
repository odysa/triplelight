"""Check references, paid work and mirrored timing on every native YAGO control."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import contact_yago as study
from contact_yago_cases import closure, count, graphs, typed
import contact_yago_external as external
import contact_yago_metrics as metrics
from contact_yago_report import receipt
import contact_yago_timing as timing

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact/yago"


class ReferenceTests(unittest.TestCase):
    def test_weights_are_different_from_reachability(self):
        g = {1: {2, 3}, 2: {3, 4}, 3: {3}}
        self.assertEqual(closure(g, 1), {2, 3, 4})
        self.assertEqual(closure(g, 3), {3})
        self.assertEqual(count(g, {1}, {1, 2}, "bag"), (1, 4))
        self.assertEqual(count(g, {1}, {1, 2}, "inverse"), (1, 4))
        self.assertEqual(count(g, {1}, {1, 2}, "shared"), (1, 1))
        self.assertEqual(count(g, {1}, {1, 2}, "star"), (2, 8))
        self.assertNotEqual(typed(4), typed(1))

    def test_unselected_literals_do_not_make_edges(self):
        rows = ["<x> <p> <y> .", "<x> <p> <y> .", '<x> <q> "y" .']
        self.assertEqual(graphs(rows, {"<p>"})["<p>"], {"<x>": {"<y>"}})
        with self.assertRaisesRegex(ValueError, "IRI"):
            graphs(rows, {"<q>"})


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = receipt(ROOT, "ledger")
        cls.timed = receipt(ROOT, "times")

    def test_complete_with_negative_results(self):
        self.assertEqual(study.verify(self.records), {"ok": 3984, "timeout": 8, "memory_limit": 56})
        references = self.records["meta"]["requests"]
        checks = external.verify(ROOT, references)
        self.assertEqual(checks["arq"], {"ok": 15, "timeout": 3})
        self.assertEqual(checks["late"], {"timeout": 3})
        self.assertEqual(checks["ox"], {"ok": 18})
        self.assertEqual(timing.verify(self.timed, self.records), {"ok": 19440})
        self.assertEqual(sum(study.active(ref["name"]) for ref in references), 81)

    def test_drop_a_memory_limit(self):
        self.assertEqual(self.records["rows"][0]["status"], "memory_limit")
        truncated = dict(self.records, rows=self.records["rows"][1:])
        with self.assertRaisesRegex(ValueError, "omitted"):
            study.verify(truncated)

    def test_different_integer_and_inconsistent_work(self):
        records = self.records["rows"]
        i = next(i for i, r in enumerate(records) if r["plan"] == "contact-retire" and r["factor_path"])
        row = records[i]
        (factor,), (dispatch,) = row["factor_path"], row["dispatch_path"]
        for patch, reason in (
            (dict(typed=typed(0)), "typed count"),
            (dict(factor_path=[dict(factor, scanned=factor["scanned"] + 1)]), "certificate partition"),
            (dict(dispatch_path=[dict(dispatch, contact_unopened=1)]), "unaccounted"),
            (dict(dispatch_path=[dict(dispatch, events=0)]), "control"),
        ):
            rows = records.copy()
            rows[i] = row | patch
            with self.assertRaisesRegex(ValueError, reason):
                study.verify(dict(self.records, rows=rows))

    def test_warmups_and_start_order(self):
        cases = metrics.panels(self.records)
        trials = list(metrics.trials(self.timed, cases))
        self.assertEqual(len(trials), 40)
        self.assertEqual(sum(len(calls) for _, calls, _ in trials), 12960)
        pairs = list(metrics.contrasts(trials))
        self.assertEqual({p[8] for p in pairs}, {18, 144})
        rows = self.timed["rows"].copy()
        self.assertEqual(rows[0]["repeat"], -1)
        rows[0] = dict(rows[0], half=1)
        with self.assertRaisesRegex(ValueError, "schedule"):
            timing.verify(dict(self.timed, rows=rows), self.records)

    def test_expiry_without_request_clock_stays_in_the_denominator(self):
        rows = self.timed["rows"].copy()
        first = dict(rows[0], status="timeout")
        del first["typed"], first[first["mode"] + "_ns"]
        rows[0] = first
        sample = dict(self.timed, rows=rows)
        self.assertEqual(timing.verify(sample, self.records), {"ok": 19439, "timeout": 1})
        groups = list(metrics.trials(sample, metrics.panels(self.records)))
        self.assertEqual(sum(len(calls) for _, calls, _ in groups), 12960)
        self.assertEqual(sum(len(valid) for _, _, valid in groups), 12920)

    def test_wrong_external_retry_is_rejected(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for engine in ("ox", "arq"):
                member = engine + ".jsonl"
                (folder / member).write_bytes((ROOT / member).read_bytes())
            lines = (ROOT / "late.jsonl").read_text().splitlines()
            lines[0] = json.dumps(dict(json.loads(lines[0]), timeout=8))
            (folder / "late.jsonl").write_text("\n".join(lines) + "\n")
            with self.assertRaisesRegex(ValueError, "retry"):
                external.verify(folder, self.records["meta"]["requests"], published=False)
