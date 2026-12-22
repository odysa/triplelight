"""Compare projected and actual multiplicities with explicit left joins. Exercise telemetry validation."""

from itertools import product
from math import prod
import unittest

from . import assignments, coefficients as c
from ..wildcard import model, oracle

A, B, K, P, Q, X, R = oracle.A, oracle.B, oracle.K, oracle.P, oracle.Q, oracle.X, oracle.R
ITEM = assignments.Job("synthetic", b"", 2, 1, 0, False)
LINE = (c.PREFIX + b"patterns=0 in=1 out=1 us=4 descriptor_bytes=80 branches=2 seeks=7 counts=14 "
        b"live=3 missing=2 edges=4 expanded=4 tails=3,5 projected=0,1,1,1 coefficients=0,2,4,7 "
        b"bits=5 outcome=accepted")


def document(n):
    links, tails = [], []
    for i in range(n):
        y, z = f"?x{2 * i + 1}".encode(), f"?x{2 * i + 2}".encode()
        links.append((X, (P, R, P)[i], y))
        tails.append((z, Q, y) if i == 1 else (y, Q, z))
    # Finish the first arm last, keeping link order separate from tail order.
    return model.select([(X, K, oracle.C)], links + tails[::-1])


def counts(graph, n):
    base = [0] * (1 << n)
    coeff = [0] * (1 << n)
    for root in (A, B):
        mask, degrees, weights = 0, [], []
        for i, p in enumerate((P, R, P)[:n]):
            ys = [o for s, t, o in graph if s == root and t == p]
            if ys:
                mask |= 1 << i
                degrees.append(len(ys))
                weights.append(sum(max(1, sum(t == Q and y == (o if i == 1 else s) for s, t, o in graph))
                                   for y in ys))
        base[mask] += prod(degrees)
        coeff[mask] += prod(weights)
    return base, coeff


class Coefficients(unittest.TestCase):
    def test_explicit_left_joins(self):
        choices = [(A, P, A), (A, P, B), (B, R, B), (A, R, A),
                   (A, Q, A), (A, Q, B), (B, Q, B)]
        keep = {(A, K, oracle.C), (B, K, oracle.C)}
        for n in range(1, 4):
            query = document(n)
            parsed = model.recognize(query)
            self.assertEqual(len(parsed.chains), n)
            for flags in product((0, 1), repeat=len(choices)):
                graph = keep | {t for t, present in zip(choices, flags, strict=True) if present}
                totals = [sum(t == Q for _, t, _ in graph)] * n
                a, b = counts(graph, n)
                c.valid(a, b, totals)
                probe = [len(oracle.matches(q, graph)) for q in parsed.probes()]
                self.assertEqual(a, model.masses(probe))
                self.assertEqual(c.counted(b, totals), len(oracle.matches(query, graph)))

    def test_trace(self):
        label, row = c.decode(LINE, ITEM, "chains")
        self.assertEqual(label, "accepted")
        self.assertEqual(row.total(), 29)
        projection = dict(cells=[0, 1, 1, 1], lower=9, upper=45)
        self.assertEqual(row.summarize((3, 5), projection), "above_floor")
        self.assertEqual(row.summarize((3, 4), projection), "different_tail")
        revised = dict(projection, cells=[0, 1, 0, 2])
        self.assertEqual(row.summarize((3, 5), revised), "different_projection")
        for old, new in [(b"bits=5", b"bits=4"), (b"out=1", b"out=0"), (b"live=3", b"live=4"),
                         (b"tails=3,5", b"tails=3"), (b"0,2,4,7", b"1,2,4,7"), (b"0,2,4,7", b"0,2,4,16"),
                         (b"expanded=4", b"expanded=3"), (b"counts=14", b"counts=0"), (b"edges=4", b"edges=3"),
                         (b"missing=2", b"missing=1"), (b"us=4", b"us=4 us=4"), (b"us=4", b"us=-1")]:
            with self.assertRaises(ValueError):
                c.decode(LINE.replace(old, new), ITEM, "chains")
        with self.assertRaises(ValueError):
            c.decode(LINE, ITEM, "off")
        with self.assertRaises(ValueError):
            c.decode(LINE + b"\n" + LINE, ITEM, "chains")
        with self.assertRaises(ValueError):
            c.decode(LINE, assignments.Job("long", b"", 2, 1, 0, True), "chains")

    def test_limits_and_zeros(self):
        self.assertEqual(c.counted([1, 2], [0]), 3)
        self.assertEqual(c.counted([0] * 7 + [1], [(1 << 64) - 1] * 3), 1)
        self.assertEqual(c.counted([1] + [0] * 7, [1 << 48] * 3), 1 << 144)
        with self.assertRaises(ValueError):
            c.vector(str(1 << 128), 1)
        with self.assertRaises(ValueError):
            c.valid([1, 2], [1, 1], [2])
        self.assertEqual(c.decode(b"", ITEM, "chains"), ("unreported", None))
        for verdict in ("budget", "overflow"):
            start = LINE.split(b"seeks=" if verdict == "budget" else b"tails=")[0]
            trace = start.replace(b"out=1", b"out=0") + b"outcome=" + verdict.encode()
            self.assertEqual(c.decode(trace, ITEM, "chains")[0], verdict)
