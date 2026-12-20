"""Query generation and independent typed bag checks for the layout pilot."""

import itertools
import json
import unittest

if __package__:
    from .pos_queries import INTEGER, digest, typed_bag, workload
    from .pos_query_summary import summarize
else:
    from pos_queries import INTEGER, digest, typed_bag, workload
    from pos_query_summary import summarize


class PosQueryTests(unittest.TestCase):
    def test_graph_duplicates_and_positive_and_negative_intersections(self):
        source = ["<a> <p> <o> .", "<a> <p> <o> .", "<b> <p> <o> .", "<a> <q> <o> .",
                  "<c> <r> <o> ."]
        queries = list(workload(source, 3))
        self.assertEqual(len(queries), 15)
        self.assertEqual(sorted(queries[0].answers), ["a", "b"])
        self.assertEqual(queries[1].answers, ("2",))
        self.assertEqual(queries[2].answers, ("b",))
        self.assertEqual(queries[3].answers, ("a",))
        self.assertEqual(sorted(queries[4].answers), ["a", "a", "b"])
        self.assertEqual(queries[13].answers, ())
        with self.assertRaises(ValueError):
            list(workload([*source, '<a> <p> "o" .'], 2))
        self.assertEqual(digest(["b", "a"]), digest(["a", "b"]))
        self.assertNotEqual(digest(["a", "b"]), digest(["a", "a", "b"]))

    def test_count_datatype_is_required(self):
        term = {"type": "literal", "value": "2", "datatype": INTEGER}
        result = {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": term}]}}
        self.assertEqual(typed_bag("count", json.dumps(result)), ["2"])
        del term["datatype"]
        with self.assertRaises(ValueError):
            typed_bag("count", json.dumps(result))

    def test_summary_requires_complete_paired_answer_checks(self):
        builds = [dict(suite="grid", variant="slice", status="ok", source_sha256="g",
                       files={"pos": {"sha256": "p"}})]
        trials = itertools.product(["http", "ids"], range(10), ["fresh", "repeat"], [0, 1])
        rows = [dict(label="grid", arm="slice@128", source_sha256="g", pos_sha256="p", start=1,
                     query=i, kind="lookup", query_sha256=str(i), mode=mode, binary_sha256=mode,
                     round=r, stage=stage, status="ok", expected_sha256="x", actual_sha256="x",
                     expected_count=1, actual_count=1, id_rows=1, ids_ns=i+1, http_ns=i+1)
                for mode, i, stage, r in trials]
        table = list(summarize(builds, rows, 2))
        self.assertEqual(len(table), 4)
        self.assertEqual(table[0][4:8], (20, 5, 10, 10))
        for change in [dict(actual_sha256="y"), dict(pos_sha256="other"), dict(id_rows=2)]:
            with self.assertRaises(ValueError):
                list(summarize(builds, [*rows[:-1], {**rows[-1], **change}], 2))
        for incomplete in (rows[:-1], [*rows, rows[0]]):
            with self.assertRaises(ValueError):
                list(summarize(builds, incomplete, 2))
