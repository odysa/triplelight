"""Admission, optional scope, probe accounting and typed bag mutation tests."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import mandatory_panel as trial, mandatory_review as review
from run_queries import canonical


def query(text):
    return f"SELECT * WHERE {{ {text} }}".encode()


class Syntax(unittest.TestCase):
    def test_top_level_and_nested_scopes_are_distinct(self):
        selector = "?x1 <urn:p> ?x2 . ?x1 <urn:q> <urn:c>"
        second = "?x2 <urn:p> ?x3 . ?x2 <urn:q> ?x4"
        detached = second.replace("x2", "x5")
        def check(body):
            return trial.shape(query(body))
        self.assertEqual(check(selector), "one")
        self.assertEqual(check(selector + " . " + second), "linked")
        self.assertEqual(check(selector + " . " + detached), "two")
        self.assertEqual(check(selector + " OPTIONAL { " + second + " }"), "one")
        self.assertIsNone(check("?x1 <urn:p> ?x2 OPTIONAL { " + second + " }"))
        self.assertIsNone(check(" . ".join([selector, second, detached])))
        self.assertIsNone(check(selector + " . ?x2 ?x5 ?x1"))
        self.assertIsNone(check(selector + " . ?x2 <urn:p> ?x2"))
        self.assertEqual(check(" . ".join([selector] * 8)), "linked")
        self.assertIsNone(check(" . ".join([selector] * 9)))

    def test_unrelated_settings_removed(self):
        with patch.dict("os.environ", {"TL_FACTOR_COUNT": "factor", "TL_CRJ_DISJOINT": "wrong",
                                       "TRIPLELIGHT_TRACE_PHASES": "1"}):
            for mode in review.MODES:
                flags, limits = trial.settings(mode, None)
                self.assertNotIn("TL_FACTOR_COUNT", flags)
                self.assertNotIn("TRIPLELIGHT_TRACE_PHASES", flags)
                self.assertEqual(flags["TRIPLELIGHT_TRACE_PLAN"], "1")
                self.assertEqual(flags.get("TL_CRJ_DISJOINT", "off"), mode)
                self.assertEqual(limits, trial.LIMITS)
            with self.assertRaises(ValueError):
                trial.settings("unexpected", None)


class Probes(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "trace"
        self.event = ("plan_trace strategy=mandatory-existence patterns=0 in=1 out=0 us=80 "
                      "mandatory_outcome=Empty mandatory_seeks=4096 mandatory_pivots=2 "
                      "mandatory_linked=1 mandatory_trials=1")
        self.proof = "plan_trace strategy=disjoint-mandatory patterns=3 in=1 out=0 us=90"

    def check(self, *lines, mode="mandatory"):
        self.path.write_text("\n".join(lines))
        return review.trace(self.path, mode)

    def test_preflight_survives_failing_fallback(self):
        witness = self.event.replace("Empty", "Witness").replace("out=0", "out=1")
        cutoff = witness.replace("Witness", "Cutoff")
        route, events = self.check(cutoff)
        self.assertEqual((route, events["seeks_Cutoff"]), ("Cutoff", 4096))
        self.assertEqual(self.check(witness)[0], "Witness")
        self.assertEqual(self.check()[0], "unreported")
        route, events = self.check(self.event, self.proof, witness)
        self.assertEqual((route, events["checks"], events["seeks"]), ("multiple", 2, 8192))
        self.assertEqual(events["confirmed_empty"], 1)
        legacy = "plan_trace strategy=disjoint-minimal patterns=3 in=1 out=0 us=1 support_seeks=32"
        self.assertEqual(self.check(legacy, mode="minimal")[1]["minimal_seeks"], 32)
        for bad in [self.proof, legacy, self.event + " mandatory_trials=1",
                    self.event.replace("4096", "4097"), self.event.replace("4096", "0"),
                    self.event.replace("pivots=2", "pivots=1"), witness.replace("trials=1", "trials=0"),
                    cutoff.replace("4096", "4095"), witness.replace("out=1", "out=0")]:
            with self.assertRaises(ValueError):
                self.check(bad)
        with self.assertRaises(ValueError):
            self.check(self.event, mode="off")


class Replies(unittest.TestCase):
    def setUp(self):
        self.job = trial.Job("a", b"", {"x", "z"}, ("x",), "open", "one", None, 0)
        self.term = dict(type="uri", value="urn:a")

    def packet(self, rows, names=("x", "z")):
        body = json.dumps(dict(head=dict(vars=names), results=dict(bindings=rows))).encode()
        return dict(reply=dict(status="ok", id_rows=len(rows)), body=body.hex())

    def test_an_external_zero_needs_exact_projected_names(self):
        empty = self.packet([])
        self.assertEqual(review.compare(self.job, empty)[0], "unverified_bag")
        self.assertEqual(review.compare(self.job, empty, 0)[0], "typed")
        self.assertEqual(review.compare(self.job, self.packet([], ("z", "x")), 0)[0], "typed")
        self.assertEqual(review.compare(self.job, self.packet([], ("z", "z")), 0)[0], "invalid_answer")
        self.assertEqual(review.compare(self.job, self.packet([{}]))[0], "missing_required")
        self.assertEqual(review.compare(self.job, empty, 1)[0], "different_rows")
        self.assertEqual(review.compare(replace(self.job, lower=1), empty)[0], "different_rows")
        for invalid in [-1, False, 1.0]:
            with self.assertRaises(ValueError):
                review.compare(self.job, empty, invalid)

    def test_nonzero_count_is_insufficient_and_unbound_cells_are_visible(self):
        row = dict(x=self.term)
        full = self.packet([row, row])
        expected = canonical(bytes.fromhex(full["body"]), False)
        known = replace(self.job, expected=expected)
        self.assertEqual(review.compare(self.job, full, 2)[0], "count_only")
        self.assertEqual(review.compare(known, full)[0], "typed")
        self.assertEqual(review.compare(known, self.packet([row]))[0], "different_rows")
        for mutant in [dict(row, z=self.term), dict(x=dict(type="literal", value="urn:a"))]:
            self.assertEqual(review.compare(known, self.packet([row, mutant]))[0], "different_bag")
        refusal = dict(reply=dict(status="oversized_rows", id_rows=100001))
        self.assertEqual(review.compare(self.job, refusal)[0], "unverified_size")
        self.assertEqual(review.compare(self.job, refusal, 100001)[0], "count_only")
        self.assertEqual(review.compare(self.job, refusal, (1 << 90) + 100001)[0], "different_rows")
        self.assertEqual(review.compare(self.job, dict(reply=dict(status="memory_limit")))[0], "unavailable")

    def test_a_completed_empty_trace_requires_final_local_confirmation(self):
        receipt = dict(status="ok", shutdown="complete", logical={"Empty": 1})
        with patch.object(review.history, "observed_attempt", return_value=receipt):
            with self.assertRaises(ValueError):
                review.score(None, self.packet([]), self.job, "mandatory")
            receipt["logical"]["confirmed_empty"] = 1
            row = review.score(None, self.packet([]), self.job, "mandatory")
            self.assertEqual(row["agreement"], "unverified_bag")

    def test_independent_packet_has_expected_scope_results(self):
        from . import mandatory_fixture as fixture
        items = list(fixture.items())
        self.assertEqual((len(items), len({i.query for i in items}), fixture.graph().count(b"\n")), (24, 24, 14))
        by_name = {i.name: canonical(i.expected, False)[0] for i in items}
        self.assertEqual([by_name[k] for k in ["outer_dead", "right_dead", "inner_dead", "free_match"]],
                         [0, 2, 4, 3])
