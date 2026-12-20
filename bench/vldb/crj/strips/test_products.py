"""Checks for generated replay stimuli and public evidence boundaries."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from .. import replay_products as run


class Fixtures(unittest.TestCase):
    def test_replay_has_only_empty_rows_and_long_reverse_lists(self):
        edges, query, count, _, lengths = run.workload("replay", 13)
        self.assertEqual(lengths, [13, 12])
        self.assertIn(b"replay-13", query)
        self.assertEqual(count, 0)
        rows = {s for s, p, _ in edges if p.endswith(":left")}
        cols = {s for s, p, _ in edges if p.endswith(":right")}
        links = [(s, t) for s, p, t in edges if p.endswith(":edge")]
        self.assertEqual([len(rows), len(cols)], lengths)
        self.assertTrue(all(s not in rows for s, _ in links))
        self.assertEqual({sum(t == v for _, t in links) for v in cols}, {13})
        for n in (0, 1, 500):
            with self.assertRaises(ValueError):
                run.workload("replay", n)

    def test_inverse_on_transposed_skew_keeps_the_answer(self):
        edges, query, count, typed, shape = run.workload("transposed", 16)
        original, _, expected, digest, sizes = run.workload("skew", 16)
        self.assertEqual((edges, count, typed, shape), (original, expected, digest, sizes[::-1]))
        self.assertIn(b"?t ^<urn:crj:edge>+ ?s", query)

    def test_recipe_failure_keeps_both_arms_and_redacts_private_text(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ"):
            root = Path(d)
            for exe in ("triplelight", "wdbench-ids", "crj-graph"):
                (root / exe).write_bytes(b"fixture")
            args = Namespace(private=root / "private", report=root / "result", release=root, exporter=None,
                             modes=["ids", "http"], sizes=[8], families=["common"], policies=["two"],
                             threads=1, timeout=10, cache_mb=8, memory_mb=8, strip=2,
                             strip_retire=False, revision="0"*40)
            token = "private marker"
            with patch.object(run, "prepare", side_effect=ValueError(token)), redirect_stdout(StringIO()):
                self.assertEqual(run.run(args), 1)
            self.assertIn(token, (args.private / "common-8/failure.txt").read_text())
            self.assertNotIn(token, args.report.read_text())
            result = json.loads(args.report.read_bytes())
            self.assertEqual(result["status"], {"fixture_error": 2})
            self.assertEqual([r["mode"] for r in result["attempts"]], args.modes)
            self.assertEqual(len((args.private / "attempts.jsonl").read_text().splitlines()), 2)
