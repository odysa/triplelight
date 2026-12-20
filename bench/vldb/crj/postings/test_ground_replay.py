"""Independent new-cursor validation of proposed allocations and order advice."""
import unittest

from ..oracle.cut import Allocation
from ..oracle.graph import Graph
from .ground import GroundCut
from .ground_replay import execute, report
from .model import run
from .report import RESULTS, lines
from .sink_checks import wheel


class Allocations(unittest.TestCase):
    def test_replay_ledger_and_reject_false_costs(self):
        rows = lines(RESULTS / "sink" / "witnesses.jsonl")
        originals = lines(RESULTS / "sink" / "ground.jsonl")
        totals = report(rows, originals)
        self.assertEqual(totals["w1"]["events"], 346080)
        self.assertEqual(totals["w4"]["events"], 331394)
        rows[-1]["witnesses"]["w1"]["events"] += 1
        with self.assertRaises(ValueError):
            report(rows, originals)

    def bind(self, graph, rows, plus, inverse, width):
        reference = run(graph, rows, plus, inverse, meeting=True, advance=False)
        free = {p for p in rows if graph.free(*p, plus) is not None}
        witnesses = []
        cut = GroundCut(graph, reference.answers, inverse, width, free, reference.lengths)
        result = cut.solve(recover=lambda p, q: witnesses.append((p, q)))
        plan, order = min(witnesses, key=lambda pair: pair[0].cost)
        checked = execute(graph, plus, inverse, width, rows, reference.answers, plan, order)
        self.assertEqual(checked["events"], result["lower"])
        self.assertLessEqual(checked["paired_events"], 2*result["lower"])
        return reference.answers, plan, order, checked

    def test_positive_cycle_requires_recorded_proof_order(self):
        graph, rows = wheel(3, 4, 2)
        answers, plan, order, c = self.bind(graph, rows, True, False, 1)
        self.assertEqual((c["events"], c["paired_events"], c["relayed"]), (6, 12, 2))
        bad = Allocation({s: 1 for s, _ in rows}, plan.reverse)
        for p, q in ((bad, order), (plan, rows), (plan, order[:-1])):
            with self.assertRaises(ArithmeticError):
                execute(graph, True, False, 1, rows, answers, p, q)
        with self.assertRaises(ValueError):
            execute(graph, True, False, 1, rows, answers, plan, order+order)

    def test_free_plan(self):
        for rows in ([], [(0, 0), (0, 1)]):
            _, _, _, c = self.bind(Graph([0], [], False), rows, False, False, 1)
            self.assertEqual((c["events"], c["paired_events"]), (0, 0))

    def test_joint_negative_cycle_and_off_graph_rows(self):
        graph = Graph(range(6), [(0, 1), (1, 2), (2, 0), (3, 5), (5, 4), (4, 3)])
        rows = [(0, 3), (1, 4), (2, 5), (6, 6), (0, 0)]
        for width in (1, 4):
            for inverse in (False, True):
                order = [(t, s) for s, t in rows] if inverse else rows
                _, _, _, c = self.bind(graph, order, False, inverse, width)
                self.assertEqual((c["events"], c["rect_no"]), (14, 2))
