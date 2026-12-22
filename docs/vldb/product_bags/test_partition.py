"""Projection, multiplicity, partial support, and blank-node adversaries."""

from collections import Counter
from itertools import product
import unittest
from unittest.mock import patch

from ..anchors import terms
from . import blanks
from .partition import finest


def blank(label):
    return dict(type="bnode", value=str(label))


def row(a, b):
    return dict(x=blank(a), y=blank(b))


class Partitions(unittest.TestCase):
    def test_parity_requires_joint_dependence(self):
        bag = Counter((a, 42, b, a ^ b) for a, b in product(range(2), repeat=2))
        self.assertEqual(finest(bag, 4).blocks, ((0, 2, 3), (1,)))
        self.assertEqual(finest({}, 2).blocks, ((0,), (1,)))
        with self.assertRaises(ValueError):
            finest({(0, 1): 0}, 2)

    def test_weighted_rectangle(self):
        bag = {(i, j): (i + 1) * (j + 1) for i, j in product(range(3), repeat=2)}
        self.assertEqual(finest(bag, 2).blocks, ((0,), (1,)))
        bag[1, 1] += 1
        self.assertEqual(finest(bag, 2).blocks, ((0, 1),))

    def test_repeated_blank_names_are_observable(self):
        relation = [row(i, j) for i, j in product(range(8), repeat=2)]
        expected = blanks.normalize(["x", "y"], relation)
        self.assertEqual(expected["raw_width"], 8)
        self.assertEqual(expected["component_width"], 1)
        self.assertEqual(expected["blanks"], 8)
        self.assertEqual(terms.normalized(["x", "y"], relation)["status"], "linked_blanks")
        swapped = [row(7 - i, 7 - j) for i, j in product(range(8), repeat=2)]
        self.assertEqual(blanks.normalize(["y", "x"], swapped), expected)
        split = [row(i, j + 8) for i, j in product(range(8), repeat=2)]
        self.assertNotEqual(blanks.normalize(["x", "y"], split)["sha256"], expected["sha256"])
        damaged = blanks.normalize(["x", "y"], relation + [relation[0]])
        self.assertEqual(damaged["status"], "linked_blanks")
        self.assertNotIn("sha256", damaged)

    def test_concrete_terms_and_outcomes(self):
        x = dict(type="uri", value="urn:value")
        data = [
            dict(x=x, y=dict(type="literal", value="1")),
            dict(x=x, y=dict(type="literal", value="1", datatype="urn:number")),
            dict(x=x, y=dict(type="literal", value="1", **{"xml:lang": "en"})),
        ]
        for rows in ([], data, data * 2):
            old = terms.normalized(["x", "y"], rows)
            now = blanks.normalize(["x", "y"], rows)
            self.assertEqual({k: now[k] for k in old}, old)
        with self.assertRaises(ValueError):
            blanks.normalize(["x"], data)
        with self.assertRaises(ValueError):
            blanks.normalize(["x", "x"], [])
        with self.assertRaises(ValueError):
            blanks.normalize(["x"], [{"x": {"value": "missing type"}}])

    def test_same_marginals_do_not_imply_equivalence(self):
        square = [row(i, j) for i, j in product(range(3), repeat=2)] * 2
        altered = square.copy()
        altered.remove(row(0, 0))
        altered.remove(row(1, 1))
        altered.extend([row(1, 0), row(0, 1)])
        a, b = (blanks.normalize(["x", "y"], rows) for rows in (square, altered))
        self.assertEqual((a["factors"], b["factors"]), (2, 1))
        self.assertNotEqual(a["sha256"], b["sha256"])
        with patch.object(blanks, "MAX_WORK", 2):
            refused = blanks.normalize(["x", "y"], altered)
        self.assertEqual(refused["status"], "blank_budget")
        self.assertNotIn("sha256", refused)


if __name__ == "__main__":
    unittest.main()
