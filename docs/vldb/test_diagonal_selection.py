"""Admission, trace bounds and typed SELECT checks for detached loop controls."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from . import diagonal_selection as trial, diagonal_score as score


def select(body):
    return f"SELECT * WHERE {{ {body} }}".encode()


class Assignment(unittest.TestCase):
    def test_eligibility_does_not_use_constants_or_source_names(self):
        for query in ("?x2 <urn:a> ?x2 . ?x0 <urn:b> ?x1",
                      "?x1 <urn:b> ?x0 . ?x1 <urn:q> ?x1"):
            self.assertTrue(trial.diagonal(select(query)))
        for query in ("?x1 ?x0 ?x1 . ?x2 <urn:b> ?x3",
                      "<urn:a> <urn:q> <urn:a> . ?x1 <urn:b> ?x0",
                      "?x1 <urn:b> ?x0 . ?x1 <urn:q> ?x2"):
            self.assertFalse(trial.diagonal(select(query)))
        with self.assertRaises(ValueError):
            trial.diagonal(select("?x1 <urn:q> ?x1 OPTIONAL { ?x1 <urn:q> ?x2 }"))

    def test_control_isolation_and_equal_limits(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"TL_CRJ_DISJOINT": "loop", "TL_FACTOR_COUNT": "factor"}):
            for mode in trial.MODES:
                flags, limits = trial.settings(mode, None)
                self.assertEqual(limits, trial.LIMITS)
                self.assertNotIn("TL_FACTOR_COUNT", flags)
                self.assertEqual(flags["TRIPLELIGHT_TRACE_PLAN"], "1")
                self.assertEqual(flags.get("TL_CRJ_DISJOINT"), None if mode == "off" else mode)
        with self.assertRaises(ValueError):
            trial.settings("typo", None)


class Outcomes(unittest.TestCase):
    def setUp(self):
        self.q = SimpleNamespace(key="hidden", variables={"x1", "x2"})

    def test_exact_empty_requires_a_matching_projection(self):
        signature = score.empty_signature(self.q.variables)
        known = score.verify(self.q, {self.q.key: ("typed", signature)}, {})
        added = score.verify(self.q, {}, {self.q.key: 0})
        self.assertEqual(known.empty, added.empty)
        self.assertNotEqual(known.stage, added.stage)
        for names, rows, expected in [
            (["x1", "x2"], [], "typed_empty"), (["x2", "x1"], [], "typed_empty"),
            (["x1"], [], "different_bag"), (["x1", "x2", "x1"], [], "different_bag"),
            (["x1", "x2"], [{}], "different_bag")
        ]:
            body = json.dumps(dict(head=dict(vars=names), results=dict(bindings=rows))).encode()
            response = dict(reply=dict(status="ok", id_rows=0), body=body.hex())
            self.assertEqual(score.compare(self.q, response, added), expected)
        with self.assertRaises(ValueError):
            score.verify(self.q, {self.q.key: ("typed", signature)}, {self.q.key: 1})

    def test_count_only_and_timeout_are_never_typed_answers(self):
        large = score.verify(self.q, {}, {self.q.key: 100001})
        for status, n, expected in [
            ("oversized_rows", 100001, "count_only"), ("oversized_rows", 100000, "different_rows"),
            ("oversized_rows", True, "different_rows"), ("oversized_bytes", 100001, "unexpected_cutoff"),
            ("ok", 100001, "unexpected_delivery"), ("timeout", None, "unavailable")
        ]:
            response = dict(reply=dict(status=status, id_rows=n))
            self.assertEqual(score.compare(self.q, response, large), expected)

    def test_seek_cap_and_trace_consistency(self):
        header = ("plan_trace strategy=disjoint-loop-guards patterns=3 in=1 out=0 "
                  "loop_outcome=NoSuccessor loop_counts=1 loop_rows=5000 loop_loaded=4500 "
                  "loop_examined=4101 loop_hits=4099 loop_skipped=3 loop_seeks=4096 loop_bytes=98328")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "trace"
            path.write_text(header)
            verdict, probes = score.trace(path, "loop-guards")
            self.assertEqual((verdict, probes["seeks"]), ("NoSuccessor", 4096))
            with self.assertRaises(ValueError):
                score.trace(path, "minimal")
            for broken in [
                header + "\n" + header, header + " loop_rows=1", header.replace("4096", "4097"),
                header.replace("4099", "4102"), header.replace("out=0", "out=1"),
                header.replace("NoSuccessor", "Exhausted"), header.replace("NoSuccessor", "Candidate"),
                header.replace("rows=5000", "rows=4000")
            ]:
                path.write_text(broken)
                with self.assertRaises(ValueError, msg=broken):
                    score.trace(path, "loop-guards")
            path.write_text("")
            self.assertEqual(score.trace(path, "loop-guards"), ("unreported", {}))

class DiskBags(unittest.TestCase):
    def test_lexical_identity_unbound_and_duplicate_positions(self):
        from . import diagonal_fixture as fixture
        jobs = {item.name: item for item in fixture.items()}
        self.assertEqual((len(jobs), fixture.graph().count(b"\n")), (16, 22))
        self.assertEqual(len(list(trial.order(list(jobs.values()), trial.MODES))), 64)
        for item in jobs.values():
            expected = item.expected
            doc = json.loads(expected)
            rows = doc["results"]["bindings"]
            n = len(rows)
            rows.reverse()
            body = json.dumps(doc).encode()
            self.assertTrue(fixture.compare(body, expected, n))
            self.assertFalse(fixture.compare(body, expected, n + 1))
            self.assertFalse(fixture.compare(body, expected, bool(n)))
            if n:
                rows.pop()
                self.assertFalse(fixture.compare(json.dumps(doc).encode(), expected, n - 1))

        def mutation(name, change):
            source = jobs[name].expected
            body = json.loads(source)
            rows = body["results"]["bindings"]
            change(rows[0])
            self.assertFalse(fixture.compare(json.dumps(body).encode(), source, len(rows)))

        mutation("lexical", lambda r: r["n"].update(value="01"))
        mutation("lexical", lambda r: r["n"].pop("datatype"))
        mutation("optional", lambda r: r.update(a=r["s"]))
        mutation("optional", lambda r: r.update(unknown=r["s"]))
        mutation("optional", lambda r: r.update(a=None))
        mutation("product", lambda r: r["s"].update(type="literal"))

    def test_unstarted_has_no_fabricated_budget_or_proof(self):
        from . import diagonal_fixture as fixture
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "never"
            item = next(fixture.items())
            ref = score.Reference("historical", 0, score.empty_signature(["s"])[1])
            for reason in ("space", "window"):
                packet = dict(mode="loop", query=trial.digest(item.query), reply=dict(status=reason))
                actual = score.score(path, packet, item, "loop", ref)
                self.assertEqual(actual, dict(status=reason, shutdown="unstarted",
                                              route="unstarted", agreement="unavailable"))
                with self.assertRaises(ValueError):
                    score.score(path.parent, packet, item, "loop", ref)
