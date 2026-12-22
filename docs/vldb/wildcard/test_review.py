"""Reject incomplete independent transcripts and inconsistent interval evidence."""

import unittest

from . import capture, model, packet, review
from .oracle import examples
from ..cardinality import java
from ..output_limits import archived, costs, output_extension
from audit_pack import parse
from prepare import digest


def synthetic():
    source = model.recognize(dict(examples())["ordinary"])
    probes = packet.assemble([("q", source)], [(b"control", 7)], {})
    raw = b"""H 10 3 4 3 3 4 4
R 0 stars 1 1 3
R 1 stars 1 0 2
R 2 stars 1 0 9
R 3 stars 1 0 7
E 4
"""
    _, rows = java.unpack(raw, 4, "scan")
    registration = dict(packet=probes.descriptor(), shapes=capture.verify_shapes(probes, rows),
                        graph=dict(expected_subjects=3, expected_triples=10))
    return probes, raw, registration


class Transcript(unittest.TestCase):
    def test_registered_digests(self):
        raw = capture.PLAN.read_bytes()
        self.assertEqual(digest(raw), capture.REGISTERED)
        self.assertEqual(digest((capture.OUT / "history.json").read_bytes()), review.HISTORY)
        history = parse((capture.OUT / "history.json").read_bytes())
        self.assertEqual(parse(raw)["packet"]["admitted"], history["all"]["count"])
        self.assertEqual(history["focus"]["history"], {"unresolved": 52})
        self.assertEqual(history["focus"]["count"] + history["other"]["count"], 73)

    def test_order_shapes_graph_postings_and_oracle(self):
        probes, raw, registration = synthetic()
        receipt, intervals = capture.validate(probes, raw, registration)
        self.assertEqual(receipt["raw"], digest(raw))
        self.assertEqual(intervals["q"]["lower"], 11)
        self.assertEqual(intervals["q"]["upper"], 27)
        for bad in [raw[:-2], raw + b"E 4\n", raw.replace(b"H 10", b"H 9"),
                    raw.replace(b"4 4\n", b"4 3\n"), raw.replace(b"R 0", b"R 1"),
                    raw.replace(b"0 9\n", b"0 11\n"), raw.replace(b"0 7\n", b"0 8\n"),
                    raw.replace(b"1 0 2", b"1 1 2"), raw.replace(b"1 0 2", b"1 0 4")]:
            with self.assertRaises(ValueError):
                capture.validate(probes, bad, registration)
        with self.assertRaises(ValueError):
            capture.validate(probes, raw, dict(registration, packet={}))


def prior(exact=None, witness=None, over=False):
    batches = {"checked": {} if exact is None else {"q": exact}}
    witnesses = {} if witness is None else {"q": archived.Witness(*witness, "control")}
    initial = costs.Proof("unknown", None, False)
    return archived.Sources(["q"], batches, {"q"} if over else set(), set(), {"q": initial}, witnesses, {})


def update(sources, bounds=(11, 27), floors=None):
    interval = {"q": dict(lower=bounds[0], upper=bounds[1])}
    return review.combine(sources, floors or {}, interval, {"raw": "fixture"}, "prior")


class Intervals(unittest.TestCase):
    def test_all_sources_constrain_reconciliation(self):
        for source in [prior(10), prior(28), prior(over=True), prior(witness=(10, True)),
                       prior(witness=(28, True)), prior(witness=(28, False))]:
            with self.assertRaises(ValueError):
                update(source)
        with self.assertRaises(ValueError):
            update(prior(), floors={"q": 28})
        for source in [prior(11), prior(27), prior(witness=(10, False)), prior(witness=(27, True))]:
            _, floors = update(source)
            self.assertEqual(floors["q"], 11)
        _, floors = update(prior(), floors={"q": 24})
        self.assertEqual(floors["q"], 24)

    def test_strict_boundary_and_collapsed_intervals(self):
        for n in [0, 1, costs.ROWS, costs.ROWS + 1, 1 << 90]:
            source, _ = update(prior(), (n, n))
            proofs, _ = output_extension.known(source)
            self.assertEqual(proofs["q"].exact, n)
        for n in [costs.ROWS, costs.ROWS + 1]:
            source, _ = update(prior(), (n, n + 1))
            proofs, _ = output_extension.known(source)
            self.assertIsNone(proofs["q"].exact)
            self.assertEqual(proofs["q"].threshold, n > costs.ROWS)
