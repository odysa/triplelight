from io import BytesIO
import json
import unittest

from closure_check import prefix_125, read_bag
from prepare import Case
from run_queries import canonical


class FullBags(unittest.TestCase):
    def test_bag_matches_benchmark_normalization_with_duplicate_witnesses(self):
        values = [["urn:b", "urn:a"], ["urn:a", "urn:b"], ["urn:b", "urn:a"]]
        rows = [dict(x=dict(type="uri", value=x), y=dict(type="uri", value=y)) for x, y in values]
        expected = canonical(json.dumps(dict(head=dict(vars=["y", "x"]), results=dict(bindings=rows))), False)
        stream = BytesIO(b"H x y\nR 2 1\nR 2 1\nR 1 2\nD 1 urn:a\nD 2 urn:b\nE 3\n")
        self.assertEqual(read_bag(stream, {"x", "y"}), expected)

    def test_truncation_wrong_count_and_missing_terms(self):
        for suffix in (b"", b"E 1\n", b"D 1 urn:a\nE 1", b"D 1 urn:a\nE 2\n",
                       b"D 1 urn:a\nD 1 urn:a\nE 1\n"):
            with self.assertRaises(ValueError):
                read_bag(BytesIO(b"H x\nR 1\n" + suffix), {"x"})

    def test_prefix_strips_only_the_fixed_tail_of_the_selected_query(self):
        base = b"SELECT * WHERE { ?x1 <urn:a> ?x2 . ?x1 (<urn:b>)+ ?x2 . "
        tail = b"?x2 (<urn:c>)+ <urn:d> .  }"
        case = Case("c2rpqs", 125, base + tail)
        prefix = prefix_125(case)
        self.assertEqual(prefix.query, base + b"}")
        self.assertEqual(prefix.variables, case.variables)
        for other in (Case("c2rpqs", 124, case.query), prefix,
                      Case("c2rpqs", 125, base + tail.replace(b"<urn:d>", b"?x3")),
                      Case("c2rpqs", 125, base + tail.replace(b"+", b"*"))):
            with self.assertRaises(ValueError):
                prefix_125(other)

    def test_empty_projection_checked(self):
        self.assertEqual(read_bag(BytesIO(b"H x\nE 0\n"), {"x"})[0], 0)
        with self.assertRaises(ValueError):
            read_bag(BytesIO(b"H y\nE 0\n"), {"x"})
