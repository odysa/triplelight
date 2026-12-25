"""Compare the paired bounds with explicit SPARQL mapping multiplicities."""

from itertools import product
import unittest

from . import frontier, pair_envelope
from ..wildcard import model, oracle

X, A, B, C = oracle.X, oracle.A, oracle.B, oracle.C
K, P, Q, R = oracle.K, oracle.P, oracle.Q, oracle.R
J, S = b"<urn:private>", b"<urn:extra>"


def shapes():
    req = (X, K, b"?x9")
    leaf = (X, J, b"?x8")
    links = [(X, p, f"?x{i}".encode()) for i, p in enumerate((P, R, S), 1)]
    tails = [(parent, Q, f"?x{i}".encode()) for i, (_, _, parent) in enumerate(links, 4)]
    for count in (2, 3):
        # Reverse completion order. The global continuation is shared.
        arms = [leaf, *links[:count], *reversed(tails[:count])]
        text = model.select([req], arms)
        shape = model.recognize(text)
        yield text, shape, list(shape.probes())


class Matched(unittest.TestCase):
    def test_reject_mixed_keys(self):
        text, shape, _ = next(shapes())
        self.assertIsNotNone(pair_envelope.signature(text, shape))
        for changed in (text.replace(Q, b"<urn:new>", 1), text.replace(P, R),
                        text.replace(b"?x1 " + Q + b" ?x4", b"?x4 " + Q + b" ?x1"),
                        text.replace(Q, S).replace(P, S), text.replace(b"?x9", C)):
            self.assertNotEqual(text, changed)
            self.assertIsNone(pair_envelope.signature(changed, model.recognize(changed)))

    def test_duplicate_bindings_and_reused_owners(self):
        short, long = shapes()
        fixed = {(A, K, A), (A, K, B), (B, K, A), (A, J, A), (A, J, B)}
        edits = [(A, P, A), (A, P, B), (B, R, B), (A, R, B), (A, S, A), (A, S, C),
                 (B, S, B), (A, Q, C), (A, Q, A), (B, Q, B)]
        for mask in product((False, True), repeat=len(edits)):
            graph = fixed | {edge for edge, live in zip(edits, mask) if live}
            sizes = [len(oracle.matches(text, graph)) for text, _, _ in (short, long)]
            rows = [tuple(model.masses([len(oracle.matches(p, graph)) for p in probes]))
                    for _, _, probes in (short, long)]
            subjects = [s for s, p, _ in graph if p == Q]
            profile = frontier.Profile(*rows, len(subjects), len(set(subjects)))
            self.assertTrue(frontier.contains(profile.vertices(), tuple(sizes)))
            coarse = frontier.Profile(*rows, len(subjects), int(bool(subjects))).vertices()
            for point in profile.vertices():
                self.assertTrue(frontier.contains(coarse, point))
