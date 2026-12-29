"""Offline negative controls and independent enrollment checks. No engine required."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore as r
import verify as v


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref, cls.built, cls.owned = r.build(BASE)

    def setUp(self):
        self.runs = json.loads((r.HERE / "run.json").read_bytes())
        self.failure = json.loads((r.HERE / "startup.json").read_bytes())

    def check(self):
        v.check_runs(self.ref, self.built, self.owned, self.runs, self.failure)

    def test_control(self):
        self.check()

    def test_duplicate_and_traversal(self):
        for bad in (b"/absolute", b"./child", b"a/../b", b"zero//one", b"a\\b"):
            with self.assertRaises(ValueError):
                r.parse(b"e" * 64 + b"  " + bad + b"\n")
        with self.assertRaises(ValueError):
            r.parse((b"e" * 64 + b"  a\n") * 2)

    def test_ambiguous_patch(self):
        patch = gzip.decompress((r.HERE / "instrument.patch.gz").read_bytes())
        with self.assertRaises(ValueError):
            r.sections(patch + patch)

    def test_exact_overlay(self):
        raw = (r.BUILD / "owned.rs").read_bytes()
        instrumented = r.guarded(raw)
        lines = instrumented.splitlines(keepends=True)
        guard = lines.pop(52)
        self.assertIn(b'slim_diagnostic_request("embedded", text)', guard)
        self.assertEqual(b"".join(lines), raw)
        for wrong in (instrumented, raw.replace(b"1 << 30", b"1 << 29"), raw + b"        |text| {\n"):
            with self.assertRaises(ValueError):
                r.guarded(wrong)

    def test_wrong_worker(self):
        self.runs["timed"]["source"]["binaries"]["stock"]["embedded"] = self.built["diag02"]
        with self.assertRaises(ValueError):
            self.check()

    def test_false_inclusion(self):
        self.failure["cohorts"]["mini"]["statuses"]["skipped"] -= 1
        with self.assertRaises(ValueError):
            self.check()

    def test_default_policy(self):
        self.runs["policy"]["optimizer_statistics"] = True
        with self.assertRaises(ValueError):
            self.check()

    def test_merged_registrations(self):
        self.runs["diagnostic"]["plan"] = self.runs["timed"]["plan"]
        with self.assertRaises(ValueError):
            self.check()

    def test_enrollment(self):
        for diag, mini, counts, arms in ((True, 288, 2240, "OR"), (False, 5184, 40320, "SOR")):
            calls = Counter()
            cells = Counter()
            for suite, n, _, _, arm, lead in v.jobs(diag):
                calls[suite] += n * (4 if diag else 8)
                cells[arm, lead] += 1
            self.assertEqual(calls, {"mini": mini, "counts": counts})
            leads = ["embedded"] if diag else ["embedded", "http"]
            self.assertEqual(cells, {(a, b): 2 if diag else 6 for a in arms for b in leads})

    def test_export_needs_history(self):
        with self.assertRaises(ValueError):
            r.build(BASE, export=("stock", r.BUILD))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--source", type=Path, default=r.BASE)
    arguments, rest = parser.parse_known_args()
    BASE = arguments.source
    unittest.main(argv=[sys.argv[0], *rest])
