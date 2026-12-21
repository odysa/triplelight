"""Check every accepted code after every prefix, including failed admissions."""

from functools import reduce
from itertools import permutations
import json
import operator
import unittest

from . import role_embedding as enc


def required(values, positions):
    origin = values[0]
    deltas = [x ^ origin for x in values]
    if positions:
        return reduce(operator.or_, deltas).bit_count()
    closure = {0}
    for y in deltas:
        closure |= {x ^ y for x in closure}
    return (len(closure)-1).bit_length()


class Embeddings(unittest.TestCase):
    def test_stability(self):
        for stream in permutations(range(8), 4):
            for w in range(4):
                for positions in (False, True):
                    model = enc.Code(w, positions=positions)
                    codes = {}
                    for x in stream:
                        before = model.origin, tuple(model.columns)
                        model.encode(x)
                        self.assertEqual(before, (model.origin, tuple(model.columns)))
                        cost = required([*codes, x], positions)
                        code = model.encode(x, add=True)
                        if cost > w:
                            self.assertIsNone(code)
                            self.assertEqual(before, (model.origin, tuple(model.columns)))
                        else:
                            self.assertNotIn(code, codes.values())
                            codes[x] = code
                            self.assertEqual(len(model.columns), cost)
                        for raw, prior in codes.items():
                            self.assertEqual(model.encode(raw, add=True), prior)
                            self.assertEqual(model.decode(prior), raw)

    def test_span_membership(self):
        model = enc.Code(2)
        active = {model.encode(x, add=True) for x in (1, 2, 4)}
        candidate = model.encode(7)
        self.assertEqual(model.decode(candidate), 7)
        self.assertNotIn(candidate, active)
        self.assertIsNone(model.encode(0, add=True))

    def test_all_bits(self):
        wide = enc.Code(64)
        self.assertEqual(wide.encode(enc.WORD-1, add=True), 0)
        for i in range(64):
            self.assertEqual(wide.encode((enc.WORD-1) ^ (1 << i), add=True), 1 << i)
        self.assertEqual(wide.decode(enc.WORD-1), 0)
        self.assertEqual(wide.encode(0), enc.WORD-1)

    def test_rank_thresholds(self):
        for n in (*range(1, 140), 255, 256, 257, 513):
            values = [2*i for i in range(n)]
            trials = {k: enc.quote(enc.relabel(values, k)) for k in enc.SHAPES}
            enc.validate(n, trials)

    def test_domains(self):
        summary = enc.verify(json.loads(enc.PACKET.read_bytes()))
        self.assertEqual(summary["native"]["coordinates"], 15)
        self.assertEqual(summary["echo"]["coordinates"], 10)
        self.assertEqual(summary["unit"]["affine"], 4)
