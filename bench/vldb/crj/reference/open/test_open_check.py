"""Exact blank-node renaming for bags with all named sources."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from open_check import signature, observed
from probe import compact_bag


class BlankBag(unittest.TestCase):
    def test_renaming_reordering_and_independent_repetition(self):
        shared = [("a", "bnode", "x"), ("a", "bnode", "x"), ("b", "bnode", "x")]
        shared += [("a", "bnode", "y"), ("a", "uri", "x")]
        answer = signature(shared)
        opposite = [(s, t, {"x": "y", "y": "x"}[v] if t == "bnode" else v)
                    for s, t, v in reversed(shared)]
        self.assertEqual(answer, signature(opposite))
        self.assertNotEqual(answer, signature(shared[:-1]))
        self.assertNotEqual(answer, signature([("a", "bnode", "y"), *shared[1:]]))
        self.assertNotEqual(answer, signature([*shared[:-1], ("a", "bnode", "x")]))

    def test_distinct_blanks_with_the_same_neighborhood_remain_distinct(self):
        left = [("a", "bnode", "x"), ("a", "bnode", "y")]
        self.assertNotEqual(signature(left), signature([left[0], left[0]]))
        row = {"s": {"type": "uri", "value": "a"}, "o": {"type": "bnode", "value": "x"}}
        document = dict(head=dict(vars=["o", "s"]), results=dict(bindings=[row, row]))
        self.assertEqual(observed(json.dumps(document), ["s", "o"]), signature([left[0], left[0]]))
        self.assertEqual(compact_bag(json.dumps(document), ["s", "o"], 2), signature([left[0], left[0]]))
        with self.assertRaises(ValueError):
            compact_bag(json.dumps(document), ["s", "o"], 1)
        row["s"]["type"] = "bnode"
        with self.assertRaises(ValueError):
            observed(json.dumps(document), ["s", "o"])
        with self.assertRaises(ValueError):
            compact_bag(json.dumps(document), ["s", "o"], 2)

    def test_compact_projection_rejects_duplicate_fields_and_untyped_cells(self):
        for row in ['{"s":{"value":"a","type":"uri"},"o":{"value":"b","type":"uri","type":"uri"}}',
                    '{"s":{"value":"a","type":"uri"},"o":{"value":"b"}}']:
            body = '{"head":{"vars":["s","o"]},"results":{"bindings":[' + row + ']}}'
            with self.assertRaises(ValueError):
                compact_bag(body, ["s", "o"], 1)


if __name__ == "__main__":
    unittest.main()
