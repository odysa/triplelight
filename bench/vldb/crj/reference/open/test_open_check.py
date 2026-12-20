"""Exact blank-node renaming for bags with all named sources."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from open_check import signature, observed
from probe import compact_bag
from open_metrics import check_event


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


class TraversalWork(unittest.TestCase):
    def test_reject_corrupt_work_even_when_the_answer_is_correct(self):
        work = dict(visited=6, active_rows=3, max_active=2, pivot_values=5,
                    residual_values=3, lower_rows=7, witnesses=9)
        answer = dict(rows=10, suffix=6, overlap=2, step_shared_objects=4, work=work)
        aggregate = dict(suffix_edges=6, rows=1, multiplicity=10, overlap_keys=2)
        lazy = dict(aggregate, strategy="open-lazy", membership_seeks=2, pivot_bytes=1024,
                    active_rows=3, max_active=2, induced_seeks=7, pivot_values=5, residual_values=3)
        scalar = dict(aggregate, strategy="open-count", visited=6)
        witness = dict(strategy="open-witness", suffix_edges=6, rows=10, witnesses=9)
        lower = dict(strategy="open-lower", suffix_edges=6, rows=0, lower_rows=7)
        for event in (lazy, scalar, witness, lower):
            check_event(event, answer, 1)
            for name in event.keys() & work.keys():
                with self.assertRaises(ValueError):
                    check_event(dict(event, **{name: event[name] - 1}), answer, 1)
        for field, value in [("induced_seeks", 2), ("membership_seeks", 4),
                             ("pivot_bytes", (1 << 20) + 1), ("overlap_keys", 1)]:
            with self.assertRaises(ValueError):
                check_event(dict(lazy, **{field: value}), answer, 1)
        with self.assertRaises(ValueError):
            check_event(dict(witness, strategy="open-empty"), answer, 1)
        compact = dict(lazy, strategy="open-compact", shifted=20, pivot_bytes=32)
        check_event(compact, dict(answer, step=10), 1)
        for change in (dict(shifted=641), dict(pivot_bytes=31)):
            with self.assertRaises(ValueError):
                check_event(dict(compact, **change), dict(answer, step=10), 1)
        dense = dict(lazy, strategy="open-pivot", step_keys=5)
        check_event(dense, dict(answer, step_keys=5), 1)
        with self.assertRaises(ValueError):
            check_event(dense, dict(answer, step_keys=6), 1)


if __name__ == "__main__":
    unittest.main()
