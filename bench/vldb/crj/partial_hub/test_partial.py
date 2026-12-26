"""Tiny synthetic controls. No binary, production graph or engine required."""
from copy import deepcopy
import unittest
from io import BytesIO
from pathlib import Path
import sys
from unittest.mock import patch
from .driver import read_frame, summarize, validate
from .cases import make, synthetic
from .evidence import gates, replay
from ..workloads.families import Batch


def proof():
    # 1->2. Then 3->2 and 3->4->9. A negative for 2 cannot abandon queued 4.
    log = dict(strategy="partial-forward", plus=True, inverse=False, predicate_known=True, pairs=2,
               events=7, rounds=7, edges=4, certificate_roots=1, skipped_vertices=1,
               pending_skips=1, positive_after_skip=1, sealed=0)
    tape = dict(v=3, strategy="partial-forward", plus=True, inverse=False, predicate_known=True,
                pairs=[[1, 9], [3, 9]], zero=[], skips=[[6, 3, 9, 2, 1, 1]],
                decisions=[[3, 1, 9, "exhaust", False], [7, 3, 9, "forward", True]],
                events=[[1, 1, 9, "f", 1, 1, 2, False], [2, 1, 9, "f", 1, 2, None, False],
                        [3, 1, 9, "f", 1, 3, None, True], [4, 3, 9, "f", 3, 1, 2, False],
                        [5, 3, 9, "f", 3, 2, 4, False], [6, 3, 9, "f", 3, 3, None, False],
                        [7, 3, 9, "f", 3, 4, 9, False]])
    return tape, log


class TestHub(unittest.TestCase):
    def test_bags(self):
        graph, triples, suite = synthetic(3, 4)
        self.assertEqual(len(graph.splitlines()), triples+1)
        self.assertEqual(len(set(graph.splitlines())), triples)
        counts = dict(gates=0, entire=0, pending=2, interleaved=4, duplicates=8, almost=1,
                      divergent=2, positive=3, cycle=1, **{"return": 3}, diagonal=1, reflexive=2, constant=2)
        for direction in ("forward", "reverse"):
            actual = {c.control: c.expected[0] for c in suite if c.direction == direction}
            self.assertEqual(actual, counts)
        self.assertEqual(synthetic(3, 4), (graph, triples, suite))

    def test_pending(self):
        trace, log = proof()
        self.assertEqual(replay(trace, log)["positive_after_skip"], 1)
        for field, col, value in (("skips", 0, 5), ("skips", 3, 4), ("skips", 4, 7),
                                  ("skips", 5, 0), ("events", 6, 9), ("decisions", 3, "seal")):
            changed = deepcopy(trace)
            changed[field][0][col] = value
            with self.assertRaises(ValueError):
                replay(changed, log)

    def test_no_whole_frontier_abandonment(self):
        trace, log = proof()
        trace["events"].pop()
        trace["decisions"][-1] = [6, 3, 9, "seal", False]
        log.update(events=6, rounds=6, edges=3, sealed=1, positive_after_skip=0)
        with self.assertRaises(ValueError):
            replay(trace, log)

    def test_accounting(self):
        baseline = dict(events=34, edges=16)
        partial = dict(events=25, edges=12, certificate_roots=1, skipped_vertices=1,
                       pending_skips=1, sealed=1)
        self.assertTrue(gates(2, 4, baseline, partial))
        for field in partial:
            row = dict(partial)
            row[field] += 1
            self.assertFalse(gates(2, 4, baseline, row))


    def test_failure_and_partial_answer(self):
        case = synthetic(2, 2)[2][0]
        wd = str(Path(__file__).resolve().parents[2] / "wdbench")
        with patch.object(sys, "path", [wd, *sys.path]):
            frame = b"ready 4\nmemory_limit 5 0 0\n"
            self.assertEqual(read_frame(BytesIO(frame), case, 4), dict(status="memory_limit", match=False))
            with self.assertRaises(ValueError):
                read_frame(BytesIO(frame+b"partial"), case, 4)

    def test_double_credit(self):
        case = synthetic(2, 2)[2][0]
        row = dict(arm="partial-forward", match=True, dispatch=[dict(
            strategy="closure-paired", eligible=True, fallback=False, reason="eligible", sealed=1)])
        self.assertIn("unconfirmed_dispatch", validate(case, [row], 2, 2, False))
        self.assertNotIn("gate_accounting", validate(case, [row], 2, 2, False))

    def test_identity_depends_on_active_graph(self):
        for reverse in (False, True):
            for goal, active in ((1, True), (2, True), (9, False)):
                batch = Batch("identity", 1, [(goal, goal)], plus=False, inverse=reverse)
                fixture = make(batch, {(1, 2)})
                self.assertIs(fixture.goal_active, active)
                self.assertEqual(fixture.expected[0], int(active))
                for known in (True, False):
                    trace = dict(v=3, strategy="partial-" + fixture.direction, plus=False, inverse=reverse,
                                 predicate_known=known, pairs=[[goal, goal]], zero=[[goal, goal, active]],
                                 events=[], skips=[], decisions=[[0, goal, goal, "zero", active]])
                    log = dict(strategy=trace["strategy"], plus=False, inverse=reverse,
                               predicate_known=known, pairs=1, events=0, rounds=0, edges=0,
                               certificate_roots=0, skipped_vertices=0, pending_skips=0,
                               positive_after_skip=0, sealed=0)
                    replay(trace, log, goal_active=fixture.goal_active)
                    with self.assertRaises(ValueError):
                        replay(trace, log)
                    trace["zero"][0][-1] = trace["decisions"][0][-1] = not active
                    with self.assertRaises(ValueError):
                        replay(trace, log, goal_active=fixture.goal_active)

    def test_absent_predicate_cannot_prove_positive_plus(self):
        trace, log = proof()
        trace.update(predicate_known=False, zero=[[1, 9, True], [3, 9, False]],
                     decisions=[[0, 1, 9, "zero", True], [0, 3, 9, "zero", False]],
                     events=[], skips=[])
        log.update(predicate_known=False, events=0, edges=0, rounds=0, certificate_roots=0,
                   skipped_vertices=0, pending_skips=0, positive_after_skip=0)
        with self.assertRaises(ValueError):
            replay(trace, log)
        trace["zero"][0][-1] = trace["decisions"][0][-1] = False
        replay(trace, log)

    def test_pressure_preserves_peer_check(self):
        case = synthetic(2, 4)[2][0]
        control = dict(strategy="forward", eligible=True, reason="capacity", fallback=True, events=4, edges=3)
        trial = dict(strategy="partial-forward", eligible=True, reason="eligible", fallback=False,
                     events=25, edges=12, certificate_roots=1, skipped_vertices=1,
                     pending_skips=1, positive_after_skip=0, sealed=1)
        rows = [dict(case=case.key, cap_mib=1, arm=d["strategy"], match=True, status="ok", issues=[],
                     dispatch=[d]) for d in (control, trial)]
        report = summarize(dict(samples=rows, issues=validate(case, rows, 2, 4, False), require_budget=False))
        self.assertFalse(report["clean"])
        self.assertEqual(report["matches"], 2)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["pressure"], [[case.key, 1, "forward", "capacity_fallback"]])
        self.assertIn("missing_proof", validate(case, rows, 2, 4, True))
        trial["events"] += 1
        self.assertIn("gate_accounting", validate(case, rows, 2, 4, False))
        rows[0].update(match=False, status="memory_limit", dispatch=[])
        self.assertIn("gate_accounting", validate(case, rows, 2, 4, False))
        trial["events"] -= 1
        report = summarize(dict(samples=rows, issues=validate(case, rows, 2, 4, False), require_budget=False))
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["pressure"], [[case.key, 1, "forward", "memory_limit"]])
        self.assertFalse(report["clean"])

    def test_fallback_is_not_activation_or_budget_evidence(self):
        case = synthetic(2, 4)[2][0]
        marker = dict(strategy="partial-forward", eligible=True, reason="capacity", fallback=True)
        row = dict(case=case.key, cap_mib=1, arm=marker["strategy"], status="ok",
                   dispatch=[marker], match=True, issues=[])
        report = summarize(dict(samples=[row], issues=[], require_budget=False))
        self.assertFalse(report["clean"])
        self.assertEqual(report["activations"], {})
        row.update(arm="default", dispatch=[])
        self.assertFalse(summarize(dict(samples=[row], issues=[], require_budget=True))["clean"])
