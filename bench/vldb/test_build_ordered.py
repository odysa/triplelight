"""Small checks for the predicate-run verification controls."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import build_ordered
else:
    import build_ordered


class PredicateGridTests(unittest.TestCase):
    def test_grid_contains_unique_pairs_and_a_partial_final_subject(self):
        out = io.BytesIO()
        build_ordered.generate(out, "predicates", 8, 3)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], b"<urn:s0000> <urn:p00000> <urn:o00000> .")
        self.assertEqual(lines[-1], b"<urn:s0002> <urn:p00001> <urn:o24009> .")
        pairs = [tuple(line.split()[:2]) for line in lines]
        self.assertEqual(len(set(pairs)), 8)
        self.assertEqual(len({p for _, p in pairs}), 3)

    def test_bad_predicate_count_never_creates_an_output(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "grid.nt"
            for count in ([], ["--predicates", "0"], ["--predicates", "9"]):
                argv = ["build_ordered.py", str(out), "--pattern", "predicates", "--rows", "8", *count]
                with patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        build_ordered.main()
                self.assertFalse(out.exists())
