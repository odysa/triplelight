"""Disjointness checks and an explicit Cartesian oracle for direct column placement."""

from itertools import chain, product
from math import prod
from types import SimpleNamespace
import unittest

from . import runner, scope
from audit_pack import parse
from prepare import digest


def shape(*atoms):
    body = " . ".join(atoms)
    variables = {token[1:] for token in body.split() if token.startswith("?")}
    job = SimpleNamespace(query=("SELECT * WHERE { " + body + " }").encode(), variables=variables)
    return scope.inspect(job)


class Trial(unittest.TestCase):
    def test_private_columns(self):
        a, b = "?x1 <urn:p>/<urn:q>* <urn:a>", "?x2 ^<urn:p>/<urn:q>+ <urn:b>"
        v, guard = "?x1 <urn:p> ?x3", "<urn:u> <urn:p> ?x1"
        self.assertEqual(shape(a, b), scope.Shape(2, 0, 0, 2))
        self.assertEqual(shape(a, v, b, guard, guard), scope.Shape(2, 2, 1, 1))
        self.assertEqual(shape(a, b, "?x4 <urn:f>/(^<urn:q>)* <urn:b>"), scope.Shape(3, 0, 0, 3))
        self.assertEqual(shape(a, b, v, "?x2 <urn:r> ?x3"), "repeated")
        self.assertEqual(shape(a, b, "?x2 <urn:r> ?x1"), "coupled")
        self.assertEqual(shape(a, b, "?x5 <urn:r> ?x4"), "coupled")
        self.assertEqual(shape(a, a), "anchor")
        self.assertEqual(shape(a, b, "?x1 ?x3 ?x4"), "predicate")
        self.assertEqual(shape(a, b, "?x1 <urn:p>/(<urn:q>|<urn:r>)* <urn:a>"), "path")
        self.assertEqual(shape(a), "width")
        self.assertEqual(shape(a, b, *([guard] * 14)), scope.Shape(2, 14, 0, 1))
        self.assertEqual(shape(a, b, *([guard] * 15)), "width")

    def test_matched_orders(self):
        jobs = [scope.Case(f"SELECT * WHERE {{ ?x1 <urn:p{i}> ?x2 }}".encode(), ("x1", "x2"), family, 4, None)
                for i, family in enumerate(["eligible", "eligible", "control", "other_small"])]
        events = [(m, q.scalar) for m, q in scope.order(jobs)]
        primary = ["off", "product", "product", "off"]
        self.assertEqual(events, [(m, False) for m in primary]
                         + [(m, True) for m in ["product", "off", "off", "product"]]
                         + [(m, False) for m in ["off", "product"] * 2])

    def test_assignment_scope(self):
        raw = (runner.OUTPUT / "scope.json").read_bytes()
        self.assertEqual(digest(raw), "c461da88f361d3b0520512871bc8720a9512ce6306918ed81c40be44cd4a8f71")
        data = parse(raw)
        study = data["scope"]
        self.assertEqual(study["eligible"] + sum(study["excluded"].values()), 1199)
        self.assertEqual(data["attempts"], 2 * (sum(study["groups"].values()) + study["eligible"]))
        self.assertEqual(study["over"], 7)
        self.assertEqual(study["features"]["components"], {"2": 8})


def explicit(axes):
    def rows(axis):
        for root, leaves in axis:
            for leaf in product(*leaves):
                yield (root, *leaf)
    return [tuple(chain.from_iterable(row)) for row in product(*(rows(axis) for axis in axes))]


def placed(axes):
    # One entry per hidden witness. Equal roots and equal output tuples
    # are distinct occurrences and must not be deduplicated.
    def weight(leaves):
        return prod(map(len, leaves))
    sizes = [sum(weight(leaves) for _, leaves in axis) for axis in axes]
    size = prod(sizes)
    if not size:
        return []
    width = sum(1 + len(a[0][1]) for a in axes)
    target = [[None] * width for _ in range(size)]
    col = 0
    for i, axis in enumerate(axes):
        stride = prod(sizes[i + 1:])
        period = stride * sizes[i]
        rank = 0
        for root, leaves in axis:
            mass = weight(leaves)
            if not mass:
                continue
            for j, posting in enumerate([(root,), *leaves]):
                step = prod(map(len, leaves[j:])) * stride
                for p, value in enumerate(posting):
                    for block in range(rank * stride, size, period):
                        for group in range(block, block + mass * stride, len(posting) * step):
                            for pos in range(group + p * step, group + (p + 1) * step):
                                if target[pos][col + j] is not None:
                                    raise AssertionError("duplicate cell")
                                target[pos][col + j] = value
            rank += mass
        col += len(axis[0][1]) + 1
    return list(map(tuple, target))


class Columns(unittest.TestCase):
    def test_mixed_degrees_repeated_witnesses_and_zeros(self):
        stars = [
            [], [(1, [])], [(1, []), (1, [])], [(2, [[4]])],
            [(2, [[4, 5]]), (2, [[4, 5]]), (3, [[6]])],
            [(4, [[], [1]]), (5, [[1], [2, 4]])],
            [(6, [[1, 3], [2, 4, 5]])], [(7, [[1, 9], []])],
        ]
        count = 0
        for dims in (2, 3, 4):
            for axes in product(stars, repeat=dims):
                self.assertEqual(placed(axes), explicit(axes))
                count += 1
        self.assertEqual(count, 4672)
