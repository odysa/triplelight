"""Small offline controls for the generator and fresh-answer checker."""

import hashlib
import io
import itertools
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare
import generate as g


class Source(unittest.TestCase):
    def test_pins(self):
        self.assertEqual(len(list(g.locks())), 24)
        g.verify(g.HERE / "arq-classpath.sha256", g.CLASSPATH)
        q = dict(g.requests())
        self.assertEqual(len(q), 160)
        self.assertEqual(
            hashlib.sha256(q["i-review-deno-01-add"]).hexdigest(),
            "e030ebf763027d103b93d5a3c57111f4c9cd61c5a0146e254270ea4367ee6d9a",
        )
        data = b"".join(k.encode() + b"\t" + v for k, v in q.items())
        self.assertEqual(hashlib.sha256(data).hexdigest(), g.INPUTS["requests.tsv"])

    def test_collision(self):
        raw = b"""version=4
[[package]]
name='p'
version='1'
[[package]]
name='p'
version='1'
source='registry+x'
[[package]]
name='p'
version='2'
dependencies=['p 1','p 1 (registry+x)']
"""
        keys, edges = g.decode(raw, 2)
        self.assertEqual(len(keys), 3)
        self.assertEqual(
            edges, {((2, "p", "2", ""), (2, "p", "1", s)) for s in ["", "registry+x"]}
        )
        for bad in (
            raw.replace(b",'p 1 (registry+x)'", b""),
            raw.replace(b"'p 1'", b"'p'"),
            raw.replace(b"version='2'", b"version='1'"),
        ):
            with self.assertRaises(ValueError):
                g.decode(bad, 2)

    def test_rectangles(self):
        for width in range(1, 9):
            roots = tuple(range(width))
            all_slots = list(itertools.product(range(4), roots))
            for lo, hi in itertools.combinations(range(len(all_slots) + 1), 2):
                parts = list(g.rectangles(lo, hi, roots))
                self.assertLessEqual(len(parts), 3)
                flat = [
                    pair
                    for events, members in parts
                    for pair in itertools.product(events, members)
                ]
                self.assertEqual(flat, all_slots[lo:hi])
        groups = list(g.selectors(1, 9, 103, tuple(range(10)), 40))
        sizes = [
            sum(len(events) * len(local) for sid, events, local in groups if sid == i)
            for i in (1, 40, 41, 42)
        ]
        self.assertEqual(sizes, [1030, 344, 343, 343])

    def test_positive_paths(self):
        graph = {(1, 2), (2, 1), (1, 3), (2, 3)}
        closures = dict(g.positive(graph, (1, 2, 3, 4)))
        self.assertEqual(closures, {1: {1, 2, 3}, 2: {1, 2, 3}, 3: set(), 4: set()})
        # Two changed edges to supplier 3. Multiple walks per slot still count once.
        rows, _ = g.answer(0, 0, [(1, 3), (2, 3)], g.Snapshot(graph, (1, 2, 3, 4)))
        self.assertEqual(rows, 4)


class Answers(unittest.TestCase):
    def test_order_and_types(self):
        def row(e):
            return {
                k: {"type": "uri", "value": f"urn:{v}"}
                for k, v in zip(compare.HEAD, ["a", e, "x", "y"], strict=True)
            }

        def body(*rows):
            return json.dumps(
                {"head": {"vars": compare.HEAD}, "results": {"bindings": rows}}
            ).encode()

        digest = hashlib.sha256(
            b"urn:a\turn:0\turn:x\turn:y\nurn:a\turn:1\turn:x\turn:y\n"
        )
        expected = (2, digest.hexdigest())
        raw = body(row(0), row(1))
        compare.check(raw, expected)
        for wrong in (
            body(row(0)),
            body(row(1), row(0)),
            body(row(0), row(0)),
            body(row(0), row(2)),
            raw.replace(b'"uri"', b'"literal"', 1),
            raw.replace(b'"results":', b'"results": {}, "results":'),
        ):
            with self.assertRaises(ValueError):
                compare.check(wrong, expected)

    def test_passes(self):
        def frames(data):
            return list(compare.native(io.BytesIO(data), ["q"], {"q": (2, "unused")}))

        raw = b"BODY 2\n{}0 0 2 9 1 4\nBODY 2\n{}0 1 2 8 1 5\n"
        self.assertEqual(frames(raw), [("q", b"{}")] * 2)
        for bad in (raw[:-1], raw + b"\n", raw[:20], raw.replace(b"0 1 2", b"0 0 2")):
            with self.assertRaises(ValueError):
                frames(bad)


if __name__ == "__main__":
    unittest.main()
