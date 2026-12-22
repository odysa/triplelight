"""Mutation controls for retained typed bags, term identities and failed probes."""

from types import SimpleNamespace
import unittest

from . import fixture, packet, runner, terms, verification
from audit_pack import parse
from factor_diagnostic import encoded
from prepare import digest


def question(body, cols=("x1",)):
    return SimpleNamespace(category="paths", query=("SELECT * WHERE { " + body + " }").encode(), variables=set(cols))


class Anchors(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(packet.stage(question("?x1 (<urn:p>|<urn:p>) <urn:b>")), "alternative")
        self.assertEqual(packet.stage(question("?x1 <urn:p>*/<urn:q>* <urn:b>")), "sequence")
        self.assertEqual(packet.stage(question("?x1 <urn:p> <urn:b> . ?x1 <urn:q> <urn:t>")), "conjunction")
        self.assertEqual(packet.stage(question("?x1 <urn:p> <urn:b>")), "single")
        self.assertIsNone(packet.stage(question("?x1 <urn:p> ?x1")))
        self.assertIsNone(packet.stage(question("?x1 <urn:p> <urn:b> . ?x2 <urn:q> ?x3", ("x1", "x2", "x3"))))
        self.assertIsNone(packet.stage(question("?x1 ?x2 <urn:b>", ("x1", "x2"))))
        self.assertIsNone(packet.stage(question("?x1 (<urn:p>|<urn:q>)* <urn:b>")))

    def test_published_inputs(self):
        raw = verification.PLAN.read_bytes()
        verification.check_plan(raw)
        with self.assertRaises(ValueError):
            verification.check_plan(raw + b"\n")
        plan = parse(raw)
        self.assertEqual(plan["limits"], verification.LIMITS)
        self.assertEqual(plan["packet"]["targets"], 3)
        self.assertEqual(plan["packet"]["checked"], 16)
        for source in runner.files():
            self.assertEqual(digest(source.read_bytes()), plan["java"][str(source.relative_to(runner.java.BENCH))])
        tests = parse((runner.OUTPUT / "bindings-fixture.json").read_bytes())
        jobs, rows = fixture.sample()
        self.assertEqual(tests["normalized"], digest(encoded(rows)))
        self.assertEqual(tests["queries"], digest(packet.packet(jobs)))
        self.assertEqual(tests["data"], digest(fixture.graph()))
        self.assertEqual(tests["statuses"][-2:], ["rows", "typed"])

    def test_no_control_loss_or_length_disagreement(self):
        jobs = {"a": None, "b": None}
        control = dict(status="typed", rows=1, sha256="0" * 64)
        reference = {"a": [1, "0" * 64]}
        size = {"b": 1}
        stopped = dict(status="timeout")
        for pair, issue in [
            ([control, stopped], {}),
            ([stopped, control], {"control_timeout": 1}),
            ([dict(control, sha256="1" * 64), control], {"control_disagreement": 1}),
            ([control, dict(control, rows=2)], {"length_disagreement": 1}),
        ]:
            report = verification.grade(jobs, reference, size, pair)
            self.assertEqual(report["conflicts"], issue)
            self.assertEqual(report["targets"], pair[1:])
        with self.assertRaises(ValueError):
            verification.grade(jobs, reference, size, [control])


class TypedBags(unittest.TestCase):
    def test_hidden_witnesses(self):
        names = ["x1"]
        rows = [dict(x1=fixture.uri("a")), dict(x1=fixture.uri("b"))]
        self.assertEqual(terms.normalized(names, rows), terms.normalized(names, rows[::-1]))
        self.assertNotEqual(terms.normalized(names, rows)["sha256"], terms.normalized(names, rows * 2)["sha256"])
        self.assertEqual(terms.normalized(names, rows * 2)["distinct"], 2)
        self.assertNotEqual(terms.term("L,MQ==,,"), terms.term("L,MDE=,,"))
        self.assertEqual(terms.term("L,YQ==,ZW4=,")["xml:lang"], "en")
        self.assertNotEqual(terms.term("U,YQ=="), terms.term("L,YQ==,,"))

    def test_isolated_blanks_and_repetitions(self):
        names = ["x1", "x2"]

        def blank(tag):
            return dict(type="bnode", value=tag)

        def bags(a, b):
            return [dict(x1=blank(a), x2=fixture.uri("a")), dict(x1=blank(b), x2=fixture.uri("b"))] * 2

        a = terms.normalized(names, bags("u", "v"))
        self.assertEqual(a, terms.normalized(names, bags("v", "z")[::-1]))
        self.assertEqual((a["blanks"], a["blank_cells"]), (2, 4))
        self.assertNotEqual(a["sha256"], terms.normalized(names, bags("v", "v"))["sha256"])
        self.assertEqual(terms.normalized(names, [dict(x1=blank("u"), x2=blank("u"))])["blanks"], 1)
        refused = terms.normalized(names, [dict(x1=blank("u"), x2=blank("v"))])
        self.assertEqual(refused, dict(status="linked_blanks", rows=1))
        with self.assertRaises(ValueError):
            terms.normalized(names, [dict(x1=blank("x"))])

    def test_truncation_costs_and_unexpected_payload(self):
        raw = (b"H 12 5 3 8 3\nA 0 complete 1 1 1 1 1 1 0 0 0\nR U,YQ==\n"
               b"A 1 rows - 1 1 1 1 1 0 0 0\nE 2\n")
        layout = [["x1"], ["x1"]]
        _, good = terms.decode(raw, layout)
        self.assertEqual([r["status"] for r in good], ["typed", "rows"])
        for bad in [
            raw[:-1], raw + b"E 2\n", raw.replace(b"rows -", b"rows 0"),
            raw.replace(b"A 0", b"A 1"), raw.replace(b"R U", b"Q U"), raw.replace(b"YQ==", b"!!!"),
            raw.replace(b"complete 1", b"complete 2049"), raw.replace(b"R U", b"R U,YQ== U"),
            raw.replace(b"1 1 1 1 1", b"1 1 1 1 2"), raw.replace(b"rows -", b"unseen -")
        ]:
            with self.assertRaises((ValueError, StopIteration)):
                terms.decode(bad, layout)
