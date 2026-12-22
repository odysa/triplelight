"""Check the closed forms separately from any worker or archive."""

from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from . import role_finger as finger, role_implicit_width as width


class Hub(TestCase):
    def test_explicit_boundaries(self):
        for n, direction in product(width.WIDTHS[:-1], width.DIRECTIONS):
            trial = width.expected(n, direction, "implicit")
            rate = trial["lookup"]
            backward = direction == "Reverse"
            keys = list(range(1, n+1)) if backward else list(range(500, 500+n))
            first = [300, 500] if backward else [1, 300]
            counts = Counter()
            reached = 0
            for row in (first, keys):
                position = 0
                for value in row:
                    live = finger.low(n) & ~(finger.low(position) | reached)
                    hit, position, path = finger.probe(keys, live, value)
                    counts["comparisons"] += n*len(path)
                    if hit is not None:
                        reached |= 1 << hit
                        counts["issued"] += n
                    else:
                        counts["exterior" if path else "empty"] += n
            self.assertEqual(reached, finger.low(n))
            for key, total in counts.items():
                self.assertEqual(total, rate[key])

    def test_cartesian_cost_and_hash_switch(self):
        for n, guard in product(width.WIDTHS, width.VARIANTS):
            row = width.expected(n, "Forward", guard)
            self.assertEqual(len(width.graph(n)), 96*n)
            self.assertEqual(row["rank_mask"]["wide"], n == 129)
            self.assertEqual(row["mass"], str(sum(a*b for a in [1]*n for b in [2]*n)))
            self.assertGreater(row["rank_mask"]["aligned"][1], row["selection"]["extra_peak"])
            if n > 128:
                self.assertFalse(any(row["lookup"].values()))

    def test_typed_mismatch(self):
        row = width.expected(32, "Reverse", "implicit")
        other = width.expected(32, "Reverse", "implicit")
        other["fold"]["checks"] = False
        other["rank_mask"]["aligned"][0] += 8
        actual = list(width.differences("fixed", other, row))
        self.assertEqual([item[1] for item in actual], ["rank_mask.aligned", "fold.checks"])

    def test_sealed_reconstruction(self):
        a = {"n.answer": b'{"a":0,"b":1}\n'}
        data = width.encode(a)
        self.assertEqual(data, width.encode(a))
        with TemporaryDirectory() as directory:
            archive = Path(directory)/"a.json.gz"
            archive.write_bytes(data)
            self.assertEqual(width.load(archive, []), a)
            with self.assertRaisesRegex(ValueError, "width coverage"):
                width.audit(archive)
        with self.assertRaisesRegex(ValueError, "lossy"):
            width.encode({"n.answer": b'{"b":1, "a":0}\n'})
