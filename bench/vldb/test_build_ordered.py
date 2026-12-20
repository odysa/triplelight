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

    def test_sparse_grid_preserves_object_equality_and_interleaves_terms(self):
        # This grid repeats some objects across different predicates.
        rows, count = 8192, 64
        dense, sparse = io.BytesIO(), io.BytesIO()
        build_ordered.generate(dense, "predicates", rows, count)
        build_ordered.generate(sparse, "sparse-predicates", rows, count)
        labels = {}
        terms = set()
        predicates = set()
        for before, after in zip(dense.getvalue().splitlines(), sparse.getvalue().splitlines(), strict=True):
            s, p, o, dot = after.split()
            original = b"<urn:o" + o.split(b"-o")[1]
            self.assertEqual(before.split(), [s, p, original, dot])
            self.assertEqual(labels.setdefault(original, o), o)
            terms.update((s, p, o))
            predicates.add(p)
        self.assertLess(len(labels), rows)
        self.assertEqual(len(predicates), count)
        ordered = sorted(terms)
        positions = sorted(ordered.index(p) for p in predicates)
        self.assertTrue(all(b > a + 1 for a, b in zip(positions, positions[1:])))

    def test_bad_predicate_count_never_creates_an_output(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "grid.nt"
            for pattern in ("predicates", "sparse-predicates"):
                for count in ([], ["--predicates", "0"], ["--predicates", "9"]):
                    argv = ["build_ordered.py", str(out), "--pattern", pattern, "--rows", "8", *count]
                    with patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit):
                            build_ordered.main()
                    self.assertFalse(out.exists())
