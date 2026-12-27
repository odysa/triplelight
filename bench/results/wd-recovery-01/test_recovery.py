"""Synthetic relations, failed controls and aggregate evidence tests. No private files."""
from copy import deepcopy
from io import BytesIO
from itertools import permutations, product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bags
import check_archive
import check_bodies
import verify


def relation(rows, columns=(b"a", b"b", b"c")):
    result = bags.Bag(columns)
    for row in rows:
        result.add(row)
    return result


def rename(rows, mapping):
    return [tuple(mapping[x] if type(x) is int else x for x in row) for row in rows]


def brute_key(rows):
    labels = sorted({x for row in rows for x in row if type(x) is int})
    return min(tuple(sorted(map(repr, rename(rows, dict(zip(labels, p))))))
               for p in permutations(range(len(labels))))


class Witness(unittest.TestCase):
    def test_small_relations_against_all_bijections(self):
        # Independent oracle including self-links, cycles, cross-row aliases,
        # duplicate rows, ground terms and unbound cells.
        edges = list(product((b"v", 0, 1), (1, 2), (0, 1, None)))
        classes, representatives = {}, {}
        for pair in product(edges, repeat=2):
            bag = relation(pair)
            expected = brute_key(pair)
            key = Stream()
            bag.commit(key)
            token = tuple(key.data)
            self.assertEqual(classes.setdefault(token, expected), expected)
            self.assertEqual(representatives.setdefault(expected, token), token)
            reverse = rename(pair, {0: 3, 1: -4, 2: 2})[::-1]
            self.assertTrue(bags.equal(bag, relation(reverse)))

    def test_equal_counts_do_not_prove_equal_bags(self):
        left = relation([(b"x", 0, 1), (b"y", 0, 1)])
        right = relation([(b"x", 8, 7), (b"y", 7, 8)])
        self.assertEqual(left.stats(), right.stats())
        self.assertFalse(bags.equal(left, right))
        isolated = relation([(b"x", 0, None), (b"y", 0, None), (b"z", 1, None)])
        changed = relation([(b"x", 0, None), (b"y", 1, None), (b"z", 1, None)])
        self.assertFalse(bags.equal(isolated, changed))

    def test_mixed_sharing_and_multiplicity(self):
        rows = [(0, 1, 0), (0, 1, 0), (0, None, b"b"), (None, 2, None), (3, 2, 4), (5, 5, 5)]
        order = {0: 7, 1: 1, 2: 3, 3: 8, 4: 6, 5: 0}
        left = relation(rows)
        self.assertTrue(bags.equal(left, relation(rename(rows[::-1], order))))
        self.assertFalse(bags.equal(left, relation(rows[:-1] + [rows[0]])))
        self.assertFalse(bags.equal(left, relation(rows[1:] + [rows[2]])))
        self.assertFalse(bags.equal(left, relation(rows, (b"b", b"a", b"c"))))

    def test_framing_and_limits(self):
        a = relation([(b"a", b"bc", None)])
        for row in ((b"ab", b"c", None), (b"a", b"bc", b""), (b"a", b"bc", 0)):
            self.assertFalse(bags.equal(a, relation([row])))
        pivots = relation([(0, i, None) for i in range(1, 8)])
        with self.assertRaises(bags.Limit):
            bags.equal(pivots, pivots)
        for data in (b"", bags.integer(100) + b"a", bags.integer(check_bodies.MAX + 1)):
            with self.assertRaises(ValueError):
                check_bodies.read_answer(BytesIO(data))

    def test_wrong_custody_stream(self):
        payload = (bags.integer(1) + b"x") * 8
        expected = verify.load()["coupled"]["archive_sha256"]
        for bad in (payload, payload[:-1], payload + b"!"):
            with self.assertRaises(ValueError):
                check_bodies.authenticate(BytesIO(bad), expected)

    def test_reader_rejects_ambiguous_input(self):
        with self.assertRaises(ValueError):
            check_bodies.unique([("x", 0), ("x", 1)])
        with self.assertRaises(ValueError):
            check_bodies.parse(b"{}")
        with self.assertRaises(ValueError):
            check_bodies.cell({"type": "bnode", "value": ""}, {})


class Stream:
    """An exact byte sequence collector for tests, independent of hashing."""
    def __init__(self):
        self.data = []

    def update(self, part):
        self.data.append(part)


class Release(unittest.TestCase):
    def test_frozen_tables(self):
        data = verify.load()
        table = verify.render(data)
        self.assertIn("6 of 8", table)
        self.assertIn("| Baseline | 1 | 1 | 1 | 1 |", table)
        self.assertIn("<!-- results -->\n" + table + "\n<!-- end results -->",
                      (verify.HERE / "README.md").read_text(encoding="utf-8"))

    def test_negative_controls(self):
        evidence = verify.load()
        for path, value in [
            ("historical_credit", True),
            ("common.swap_mib", False),
            ("coupled.row_cap", 1250000),
            ("coupled.readers.http.bags_sha256", "x"),
            ("coupled.readers.independent.controls_passed", 2),
            ("coupled.readers.embedded.labels", 86),
            ("coupled.checks.http.independent_rechecks", 2),
            ("enlarged.deadline_seconds", 60),
            ("enlarged.counts.deadline", 1),
            ("enlarged.counts.cleaned", 7),
            ("enlarged.observed_group_sha256", "a" * 64),
            ("enlarged.counts.deadline_without_final_worker_ledger", 0),
            ("enlarged.counts.extra", 1),
        ]:
            with self.subTest(path=path):
                d = deepcopy(evidence)
                target, fields = d, path.split(".")
                for key in fields[:-1]:
                    target = target[key]
                target[fields[-1]] = value
                with self.assertRaises(ValueError):
                    verify.render(d)
        with patch.object(check_archive, "bounded", return_value=b"unauthenticated"):
            with self.assertRaises(ValueError):
                check_archive.authenticated(Path("."), evidence["enlarged"]["archive_sha256"])

    def test_no_failed_bucket_can_disappear(self):
        for change in ("remove", "change", "duplicate"):
            d = verify.load()
            histogram = d["enlarged"]["joint_histogram"]
            if change == "remove":
                histogram.pop(0)
            elif change == "change":
                histogram[0]["outcomes"]["baseline"]["http"] = "verified"
            else:
                histogram.append(deepcopy(histogram[0]))
            with self.assertRaises(ValueError):
                verify.render(d)


if __name__ == "__main__":
    unittest.main()
