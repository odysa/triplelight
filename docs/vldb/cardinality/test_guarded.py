"""Verify the guarded product ledger without a live graph or JVM."""
from itertools import product
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from . import guarded, guarded_fixture, guarded_trial, pair_plan, separator, separator_comparison
from audit_pack import parse
from prepare import digest


class GuardedMeasurement(TestCase):
    def test_pins_and_fixtures(self):
        guarded_trial.registration()
        source = parse((guarded.EVIDENCE / "fixtures.json").read_bytes())
        self.assertEqual(source["query"].encode(), guarded_fixture.QUERY)
        self.assertEqual(set(source["cases"]), {name for name, _ in guarded_fixture.fixtures()})
        for name, graph in guarded_fixture.fixtures():
            case = source["cases"][name]
            data = "".join(" ".join(map(guarded_fixture.pair_fixture.iri, t)) + " .\n" for t in graph)
            self.assertEqual(case["data_sha256"], digest(data.encode()))
            stream = ("\n".join(case["stream"]) + "\n").encode()
            measured = guarded.decode(stream, fixture=True)
            self.assertEqual(measured["rows"], guarded_fixture.explicit(graph))
            self.assertEqual(measured["rows"], case["explicit"])
            self.assertEqual(measured["rows"], case["arq"][0]["size"])
        self.assertEqual(source["cases"]["terms"]["explicit"], 12)

    def test_mutations_of_identity(self):
        query = guarded_fixture.QUERY
        pair_plan.forms(query, guarded.SHAPE)
        for bad in [query.replace(b"?x3", b"?x2"), query.replace(b"<u:Q>", b"<u:P>"),
                    query.replace(b"<u:A>", b"?x1"), query.replace(b"?x2", b"?x4", 1)]:
            with self.assertRaises((ValueError, AssertionError)):
                pair_plan.forms(bad, guarded.SHAPE)

    def test_reject_bad_totals_or_order(self):
        raw = b"H 21 6 2 8 3 24\nR 0 21\nA 3 8 4 4 6 24\nE 1\n"
        self.assertEqual(guarded.decode(raw, fixture=True)["rows"], 24)
        for bad in [raw[:-1], raw.replace(b"R 0 21", b"R 0 20"), raw.replace(b"8 3 24", b"8 3 32"),
                    raw.replace(b"6 24", b"6 23"), raw.replace(b"3 8 4", b"7 8 4"),
                    raw.replace(b"3 8 4", b"4 8 4"), raw.replace(b"3 8 4", b"3 18 4")]:
            with self.assertRaises(ValueError):
                guarded.decode(bad, fixture=True)
        with self.assertRaises(ValueError):
            guarded.decode(raw)

    def test_prior_response_blocks_open(self):
        for arms in product([*sorted(separator.FAILED), "count"], repeat=2):
            pair = {k: {"status": v} for k, v in zip(separator.ARMS, arms, strict=True)}
            packet = ({}, {"focus": [guarded.LABEL]}, {guarded.LABEL: pair})
            with patch.object(separator_comparison, "read", return_value=packet):
                self.assertEqual(guarded.trigger(Path("."))["needed"], "count" not in arms)
                if "count" in arms:
                    with patch.object(guarded_trial, "registration", return_value={}):
                        with self.assertRaisesRegex(ValueError, "prior count present"):
                            guarded_trial.capture(None, None, None, None, None, None)
