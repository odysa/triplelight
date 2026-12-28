"""Small synthetic positive and negative controls. No engine or private data."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture

r = capture.r


class Checks(unittest.TestCase):
    def setUp(self):
        d = r.Demand("<x>", "<y>", 1, 2, 1)
        miss = r.Demand("<x>", "<z>", 1, 2, 1)
        rows = [r.binding("demo", i, "<x>", "<y>", True) for i in (0, 2)]
        self.q = r.Query("<p>", False, [d, miss, d], rows)
        self.events = [line.split() for line in (
            "B 3 0", "D <x> <y>", "C 0 <p> <x> 1 0 2 1",
            "D <x> <z>", "C 0 <p> <x> 1 1 0 0", "D <x> <y>", "E 2")]
        self.values = (3, 0, 2, 1, 2, 1, 1, 2, 2, 1, 4, 2)

    def test_positive_length(self):
        self.assertEqual(r.closure({}, "x"), (set(), 1, 0))
        self.assertEqual(r.closure({"x": ["y"], "y": ["x"]}, "x")[0], {"x", "y"})
        self.assertEqual(r.closure({"x": ["y", "z"], "y": ["z"]}, "x"), ({"y", "z"}, 3, 3))

    def test_nonlocal_duplicate_and_shared_root(self):
        self.assertEqual(capture.parse(iter(self.events), self.q), ("sc.", self.values))
        self.assertEqual(r.metrics(self.q, "sc."), self.values)
        for route in ("ss", ".cs", "scs", "sc..", "sx."):
            with self.assertRaises(ValueError):
                r.metrics(self.q, route)

    def test_event_tampering(self):
        for i, field, value in ((0, 2, "1"), (1, 2, "<z>"), (2, 1, "1"), (2, 4, "0"),
                                (2, 6, "0"), (2, 7, "3"), (4, 6, "2"), (6, 1, "1")):
            trace = [row.copy() for row in self.events]
            trace[i][field] = value
            with self.assertRaises(ValueError):
                capture.parse(iter(trace), self.q)
        for trace in (self.events[:2] + self.events[3:], self.events[:-1] + self.events[4:]):
            with self.assertRaises(ValueError):
                capture.parse(iter(trace), self.q)

    def test_lexical_bag(self):
        def doc(rows):
            return json.dumps({"head": {"vars": ["slot", "x", "y"]}, "results": {"bindings": rows}})
        rows = self.q.answers
        self.assertEqual(capture.body(doc(rows), self.q), r.fingerprint(rows))
        lexical = dict(rows[1], slot=dict(rows[1]["slot"], value="02"))
        for bad in (doc(rows[::-1]), doc(rows[:1]), doc([rows[0], lexical]), '{"x":1,"x":2}'):
            with self.assertRaises(ValueError):
                capture.body(bad, self.q)

    def test_replay(self):
        queries = {"v-demo": self.q}
        routes = r.table(r.WITNESS, [("v-demo", "sc.", r.fingerprint(self.q.answers))])
        rows = [("v-demo", a, s, *self.values) for a in r.APIS for s in (0, 1)]
        expected = r.table(r.HEADER, rows)
        self.assertEqual(r.replay(queries, routes, expected), {"v-demo": self.values})
        for bad in (rows[::-1], rows[:-1], rows + rows, [(*rows[0][:-1], 0), *rows[1:]]):
            with self.assertRaises(ValueError):
                r.replay(queries, routes, r.table(r.HEADER, bad))
        with self.assertRaises(ValueError):
            r.replay(queries, routes.replace(b"sc.", b"ss."), expected)


if __name__ == "__main__":
    unittest.main()
