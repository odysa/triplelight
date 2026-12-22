"""Path topology, source-pinned HDT controls and transcript integrity."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import fixture, reference, scope, wire
from audit_pack import parse
from factor_diagnostic import encoded
from prepare import digest

HEADER = b"H 2 2 1 2 0\n"
WORK = b" 0 0 0 0 0 0 0 0\n"
ROW = b"R U,dXJuOmE= B,Yg==\n"
END = b"E 1\n"


def shape(*expressions):
    body = " . ".join(expressions)
    names = {v[1:] for v in body.split() if v.startswith("?")}
    return scope.inspect(SimpleNamespace(query=f"SELECT * WHERE {{ {body} }}".encode(), variables=names))


class Geometry(unittest.TestCase):
    def test_scopes(self):
        prefix, plain = fixture.PREFIX, fixture.ONE
        self.assertEqual(shape(prefix, plain), scope.Shape(1, 1, 0, 0))
        self.assertEqual(shape(plain, prefix, plain, "?x2 <urn:q> ?x3"), scope.Shape(1, 1, 1, 1))
        self.assertEqual(shape(prefix), "no_fixed_component")
        self.assertEqual(shape(prefix, "?x2 <urn:q> ?x3"), "no_fixed_component")
        self.assertEqual(shape(prefix, plain, prefix), "anchor")
        self.assertEqual(shape(prefix, plain, "?x2 <urn:q> ?x1"), "unassigned_or_coupled")
        self.assertEqual(shape(prefix, plain, "?x3 <urn:q> ?x3"), "unassigned_or_coupled")
        self.assertEqual(shape(prefix, plain, "?x1 <urn:q> ?x3", "?x2 <urn:q> ?x3"), "shared_leaf")
        self.assertEqual(shape(prefix, plain, "?x1 ?x4 ?x3"), "predicate")
        self.assertEqual(shape(prefix, plain, "?x1 <urn:q>+ ?x3"), "expression")
        self.assertEqual(
            shape(prefix, plain, fixture.TWO, plain.replace("x2", "x4"), plain.replace("x2", "x5")),
            "components",
        )

    def test_pinned_receipts(self):
        plan = reference.check(reference.PLAN.read_bytes())
        self.assertEqual((plan["packet"]["checked"], plan["packet"]["targets"]), (20, 1))
        raw = (reference.OUTPUT / "scope.json").read_bytes()
        self.assertEqual(digest(raw), "08066162d7847c3928c0274546ef81cccf90c559a827fb457efd213e66485818")
        roster = parse(raw)
        self.assertEqual(roster["admitted"] + sum(roster["exclusions"].values()), roster["paths"])
        self.assertEqual(roster["evidence"], {"typed": 46, "over": 56, "within": 1})
        sample = parse((reference.OUTPUT / "fixture.json").read_bytes())
        jobs, expected = fixture.sample()
        fixture.overwide(jobs)
        self.assertEqual(digest(encoded(expected)), sample["normalized"])
        self.assertEqual(digest(fixture.packet.packet(jobs)), sample["queries"])
        self.assertEqual(digest(fixture.GRAPH), sample["data"])
        self.assertEqual(digest(reference.transform()), sample["adapter"])


class Transcript(unittest.TestCase):
    def decode(self, case):
        return wire.decode(HEADER + case + END, [["x", "y"]])[1][0]

    def test_identity(self):
        record = self.decode(b"A 0 complete 2049" + WORK + ROW * 2049)
        self.assertEqual(record["status"], "renamed")
        self.assertEqual((record["rows"], record["distinct"], record["blanks"]), (2049, 1, 1))
        self.assertEqual(self.decode(b"A 0 complete 0" + WORK)["rows"], 0)
        alternate = b"R U,dXJuOmE= B,Yw==\n"
        split = self.decode(b"A 0 complete 2049" + WORK + ROW * 2048 + alternate)
        self.assertNotEqual(record["sha256"], split["sha256"])

    def test_refusal(self):
        self.assertNotIn("sha256", self.decode(b"A 0 rows -" + WORK))
        for case in (
            b"A 1 rows -" + WORK,
            b"A 0 bytes 1" + WORK + ROW,
            b"A 0 timeout -" + WORK + ROW,
            b"A 0 complete 100001" + WORK,
            b"A 0 complete 1" + WORK + b"R U,YQ==\n",
            b"A 0 complete 1" + WORK + ROW + END,
        ):
            with self.assertRaises(ValueError):
                self.decode(case)
        with patch.object(wire, "WIRE", len(ROW) - 1):
            self.decode(b"A 0 complete 1" + WORK + ROW)
            with self.assertRaises(ValueError):
                self.decode(b"A 0 complete 2" + WORK + ROW * 2)
