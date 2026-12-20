"""Counterexamples and exhaustive three-node strip replay, including loops."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from ..oracle.graph import Graph, LimitExceeded
from ..twolabel.replay import STRATEGIES, simulate
from .__main__ import report
from .replay import assess


def emit(graph, left, right, strategy="paired", slots=2, *, inverse=False, pick=None, local_labels=False):
    """Independent valid row-major sweeps. Record even redundant zero-event pivots."""
    swap = len(left) < len(right)
    rows, cols = (right, left) if swap else (left, right)
    width = slots - 1
    trace = dict(v=2, strategy=strategy, slots=slots, transposed=swap, inverse=inverse,
                 predicate_known=True, plus=True, zero=[], strips=[], events=[], decisions=[], pairs=[])
    reachable = set()
    for s in left:
        fringe = [s]
        seen = set()
        for v in fringe:
            for u in graph.orient(inverse)[0].get(v, ()):
                if u not in seen:
                    seen.add(u)
                    fringe.append(u)
        reachable.update((s, v) for v in seen if v in right)
    total = 0
    for start in range(0, len(cols), width):
        band = list(cols)[start:start+width]
        pivots = list(product(rows, band))
        if pick is not None:
            pivots = pick(pivots)
        endpoints = set(rows) | (set(band) if local_labels else set(cols))
        part = simulate(graph, pivots, True, swap ^ inverse, strategy, endpoints)
        base = len(trace["events"]) // 2
        for event in part["events"] + part["decisions"]:
            event[0] += base
        for key in ("events", "decisions", "pairs"):
            trace[key].extend(part[key])
        count = sum(left[s] * right[t] for s, t in reachable if (s if swap else t) in band)
        total += count
        trace["strips"].append([len(trace["events"]) // 2, len(trace["pairs"]), count])
    fixture = dict(source_ids=list(left), target_ids=list(right), source_weights=list(left.values()),
                   target_weights=list(right.values()), count=total)
    return trace, fixture


class Replay(unittest.TestCase):
    def test_all_graphs_include_forward_and_reverse_replay(self):
        for bits in range(512):
            graph = Graph([1, 2, 3], [(i+1, j+1) for i in range(3) for j in range(3)
                                     if bits & (1 << (3*i + j))])
            for inverse, strategy, slots in product((False, True), STRATEGIES, (2, 3)):
                trace, fixture = emit(graph, {2: 5, 1: 4}, {1: 7, 3: 8, 2: 6}, strategy, slots, inverse=inverse)
                info = assess(graph, trace, fixture)
                self.assertEqual(info["matches"], fixture["count"])
                self.assertEqual(info["peak_cursors"], slots)
                self.assertEqual(info["work"], len(trace["events"]))
                self.assertTrue(info["transposed"])

    def test_replay_penalty_reaches_bound(self):
        graph = Graph(range(1, 54), list(product(range(40, 53), range(20, 32))))
        trace, fixture = emit(graph, dict.fromkeys(range(1, 14), 1), dict.fromkeys(range(20, 32), 1),
                              slots=4, pick=lambda keys: keys[::3])
        info = assess(graph, trace, fixture)
        self.assertEqual((info["work"], info["opt"], info["ratio"]), (104, 13, "8"))
        self.assertEqual((info["strip_opt"], info["truncated"], info["bound"]), (52, 52, 104))
        self.assertEqual((info["row_admissions"], info["column_admissions"]), (52, 4))

    def test_exterior_must_exclude_other_strips(self):
        graph = Graph(range(1, 5), [(1, 4), (4, 3)])
        for strategy in ("hub", "two"):
            for local in [False, True]:
                trace, fixture = emit(graph, {1: 2, 2: 1}, {3: 1, 4: 5}, strategy, local_labels=local)
                if local:
                    with self.assertRaises(ValueError):
                        assess(graph, trace, fixture)
                else:
                    self.assertEqual(assess(graph, trace, fixture)["matches"], 12)

    def test_reject_corrupted_rounds_boundaries_roles_and_weights(self):
        graph = Graph(range(1, 5), [(1, 3), (2, 4), (1, 4)])
        trace, fixture = emit(graph, {1: 2, 2: 4}, {3: 7, 4: 5})
        self.assertEqual(assess(graph, trace, fixture)["matches"], 44)
        for key, val in (("slots", 1), ("transposed", True), ("zero", [0]),
                         ("predicate_known", False), ("v", 1), ("plus", False),
                         ("strips", trace["strips"][:1]), ("strips", [[1, True, 0], [2, 4, 0]])):
            with self.assertRaises(ValueError):
                assess(graph, dict(trace, **{key: val}), fixture)
        for key, row, col, value in (("events", 0, 5, True), ("events", 2, 5, 20),
                                     ("strips", 1, 2, 0), ("strips", 1, 0, 1),
                                     ("decisions", 0, 0, 0), ("pairs", 0, 1, 4)):
            broken = deepcopy(trace)
            broken[key][row][col] = value
            with self.assertRaises(ValueError):
                assess(graph, broken, fixture)
        for key, value in (("source_ids", [1, 1]), ("target_weights", [1]), ("count", True)):
            with self.assertRaises(ValueError):
                assess(graph, trace, dict(fixture, **{key: value}))

    def test_omitted_uncertified_cell_and_row_reopen_are_invalid(self):
        graph = Graph(range(1, 5), [(1, 3), (2, 3), (1, 4), (2, 4)])
        for select in (lambda p: p[:1], lambda p: [p[0], p[2], p[1], p[3]]):
            trace, fixture = emit(graph, {1: 1, 2: 1}, {3: 1, 4: 1}, slots=3, pick=select)
            with self.assertRaises(ValueError):
                assess(graph, trace, fixture)

    def test_empty_product_and_offline_caps(self):
        graph = Graph([1, 2], [(1, 2)])
        for left, right in (({}, {}), ({1: 1}, {}), ({}, {2: 2})):
            info = assess(graph, *emit(graph, left, right))
            self.assertEqual((info["work"], info["opt"], info["ratio"]), (0, 0, None))
        trace, fixture = emit(graph, {1: 1}, {2: 1})
        for limits in (dict(max_events=1), dict(max_cells=0)):
            with self.assertRaises(LimitExceeded):
                assess(graph, trace, fixture, **limits)

    def test_report_does_not_publish_private_ids(self):
        graph = Graph([999901, 999902], [(999901, 999902)])
        trace, fixture = emit(graph, {999901: 1}, {999902: 1})
        with tempfile.TemporaryDirectory() as name:
            files = [Path(name) / stem for stem in ("graph", "trace", "factors")]
            for f, obj in zip(files, (dict(nodes=list(graph.nodes), edges=[[999901, 999902]]), trace, fixture)):
                f.write_text(json.dumps(obj) + "\n")
            data = report(*files)
            self.assertEqual((data["batches"], data["verified"]), (1, 1))
            self.assertNotIn("999901", json.dumps(data["metrics"]))
            files[1].write_text("")
            with self.assertRaises(ValueError):
                report(*files)
