"""Cross-check the new oracle with raw SPO filtering and independent readers."""

import json
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import unittest

import fanout
import matrix
from questions import MAX, ORDERS, SPO, proof, scalar
from resources import identity


class Challenge(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "rows.bin"
        self.rows = sorted(
            (s, 3 + r % 3, 31 - r)
            for r in range(17)
            for s in [*range(0, r * 4, 3), MAX]
        )
        self.source.write_bytes(b"".join(SPO.pack(*t) for t in self.rows))
        self.old = {(3, 31), (4, 30)}
        self.hot = (3, 16)
        self.folder = self.root / "fanout"
        self.meta = fanout.prepare(self.source, self.folder, self.old, self.hot)
        self.queries, self.gold, _ = matrix.packet(self.folder, identity(self.source))

    def test_fresh_and_reproducible(self):
        other = self.root / "second"
        self.assertEqual(
            fanout.prepare(self.source, other, self.old, self.hot), self.meta
        )
        anchors = self.meta["anchors"]
        self.assertEqual(len(anchors), 9)
        self.assertEqual(anchors[-1][:2], list(self.hot))
        self.assertFalse(self.old.intersection((p, o) for p, o, n in anchors))
        self.assertEqual(self.meta["requests"], 324)
        self.assertEqual(len(self.meta["candidates"]), 14)

    def test_bad_input(self):
        for data in (self.rows[::-1], self.rows + [self.rows[-1]], self.rows[:3]):
            self.source.write_bytes(b"".join(SPO.pack(*t) for t in data))
            with self.assertRaises(ValueError):
                fanout.choose(self.source, self.old, self.hot)

    def tail(self, i, prefix):
        a, b, c = ORDERS[i]
        return sorted((t[c], t) for t in self.rows if [t[a], t[b]] == prefix)

    def reference(self, op, args):
        if op.startswith("intersect"):
            sides = [{s for s, _ in self.tail(i, [a, b])} for i, a, b in args]
            values = sorted(set.intersection(*sides))
            if op == "intersect_count":
                return scalar(len(values))
            return proof((s,) for s in values)
        i, prefix, *bounds = args
        rows = self.tail(i, prefix)
        if op == "count":
            return scalar(len(rows))
        suffix = [(s, t) for s, t in rows if s >= bounds[0]]
        if op == "seek":
            return proof(t for _, t in suffix[:1])
        return proof(t for s, t in suffix if bounds[1] is None or s < bounds[1])

    def test_every_field_with_independent_filter(self):
        queries = json.loads(self.queries.read_bytes())
        for query, answer in zip(queries, self.gold, strict=True):
            expected = self.reference(answer["op"], query[answer["op"]])
            self.assertEqual({k: answer[k] for k in expected}, expected)

    @unittest.skipUnless(os.environ.get("RELATION_TRIAL"), "requires the trial binary")
    def test_readers(self):
        exe = os.environ["RELATION_TRIAL"]
        for arm in ("A", "B", "C", "D", "E-anchors-fold", "F-runs-reverse"):
            with self.subTest(arm=arm):
                image = self.root / arm
                run(
                    [exe, arm, "build", self.source, image],
                    capture_output=True,
                    check=True,
                )
                result = run(
                    [exe, arm, "proof", image, self.queries],
                    capture_output=True,
                    check=True,
                )
                path = self.root / (arm + ".jsonl")
                path.write_bytes(result.stdout)
                matrix.validate(path, self.gold, True)
