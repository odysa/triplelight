"""Synthetic checks for the opt-in plateau probe. No worker binaries required."""

from collections import Counter
from contextlib import nullcontext
import csv
import json
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch

import paired_trace
from plateau.oracle import matrix
import probe_plateau as probe


def capture(batch):
    return Mock(finish=Mock(return_value=dict(error=None, batches=[batch])))


def first_batch():
    return dict(strategy="plateau2-paired", reason="eligible", eligible=True, fallback=False,
                plus=True, inverse=False, rows=5, pairs=4, sources=2, targets=2,
                rounds=14, events=22, seeks=19, edges=16, items=19, ties=8, bid_cells=20, bid_steps=15, bid_ticks=698408,
                bid_activations=4, free_rounds=0, bid_saturations=4, bid_saturated_first=1,
                bid_saturated_deliveries=4, bid_untouched=0, bid_excess=0)


class Plateau(unittest.TestCase):
    def test_generated_bags_against_positive_closure(self):
        edges = set()
        for line in probe.graph():
            s, t = re.findall(r"urn:n\d+", line)
            edges.add((s, t))
        self.assertEqual(len(edges), 18)
        reached = set(edges)
        for vertex in sorted({x for edge in edges for x in edge}):
            reached.update({(s, t) for s, a in reached for b, t in reached if a == b == vertex})
        self.assertIn(("urn:n05", "urn:n05"), reached)
        names = set()
        for shape, inverse, query, expected in probe.cases():
            names.add((shape, inverse))
            path = b"(^:p)" if inverse else b":p"
            star = b"*" in query
            self.assertIn(path + (b"*" if star else b"+"), query)
            bindings = re.findall(r"\(:(n\d+) :(n\d+)\)", query.decode())
            pairs = [("urn:" + s, "urn:" + t) for s, t in bindings]
            actual = Counter((s, t) for s, t in pairs if ((t, s) if inverse else (s, t)) in reached
                             or star and s == t)
            self.assertEqual(actual, expected)
            if shape in ("paired", "meeting"):
                self.assertEqual(actual[pairs[2]], 2)
        self.assertEqual(len(names), 28)

    def test_projected_census_for_every_query_and_orientation(self):
        # Independent frozen rows must agree with the live oracle. The same
        # columns from the real workers are checked by probe_plateau.py.
        observed = set()
        with (Path(__file__).parent / "plateau" / "counters.tsv").open() as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                name = row.pop("case")
                strategy = row.pop("strategy")
                inverse = name.endswith("-inverse")
                shape = name.removesuffix("-inverse")
                case = probe.CASES[shape, inverse]
                self.assertEqual(len(case.truth()), int(row.pop("bindings")))
                row.pop("width")
                batch = dict(strategy=strategy, eligible=True, fallback=False, reason="eligible",
                             plus=not case.star, inverse=inverse, **{k: int(v) for k, v in row.items()})
                cap = capture(batch)
                probe.inspect(cap, strategy, shape, inverse)
                cap.finish.assert_called_once_with("baseline", strategy)
                self.assertNotIn((shape, inverse, strategy), observed)
                observed.add((shape, inverse, strategy))
        self.assertEqual(observed, {(s, i, mode) for s, i in probe.CASES for mode in probe.PLATEAUS})

    def test_each_known_ledger_obeys_census_limits(self):
        seen = witnesses = 0
        for case, strategy, result in matrix():
            total = result["total"].copy()
            distinct_edges = sum(bool(e[5]) and bool(e[9]) for e in result["events"])
            total.update(strategy=strategy, eligible=True, fallback=False, reason="eligible",
                         counts=0, scheduler_ns=1, probe_ns=1, peak_bytes=4096, bid_bytes=1024,
                         reused=total["events"] - total["items"], edge_items=distinct_edges,
                         reused_edges=total["edges"] - distinct_edges)
            paired_trace.bid_fields(total)
            seen += 1
            if case.name == "paired-third" and strategy == "plateau2-paired":
                # Four positions have at most three copies apiece. Nine
                # saturated replies with a single saturated first read
                # require four excess copies and leave no room for a fifth.
                witnesses += 1
                self.assertEqual(total["bid_excess"], 4)
                for excess in (0, 1, 2, 3, 5):
                    with self.assertRaises(ValueError):
                        paired_trace.bid_fields(dict(total, bid_excess=excess))
                with self.assertRaises(ValueError):
                    paired_trace.bid_fields(dict(total, bid_untouched=5))
        self.assertEqual((seen, witnesses), (168, 1))

    def test_typed_duplicate_results(self):
        row = {k: dict(type="uri", value="urn:n" + v) for k, v in zip("st", ("30", "14"))}
        bag = dict(head=dict(vars=["s", "t"]), results=dict(bindings=[row, row]))
        self.assertEqual(probe.answer(json.dumps(bag)), Counter({("urn:n30", "urn:n14"): 2}))
        for wrong in (dict(type="literal", value="urn:n14"), dict(type="uri", value=14),
                      dict(type="uri", value="urn:n14", datatype="urn:extra")):
            row["t"] = wrong
            with self.assertRaises(ValueError):
                probe.answer(json.dumps(bag))

    def test_dispatch_is_mandatory_and_complete(self):
        def inspect(trace):
            probe.inspect(Mock(finish=Mock(return_value=trace)), "plateau2-paired", "paired", False)

        batch = first_batch()
        inspect(dict(error=None, batches=[batch]))
        for wrong in (dict(error="malformed_trace", batches=[batch]), dict(batches=[batch]),
                      dict(error=None), dict(error=None, batches=[]), dict(error=None, batches=[batch, batch])):
            with self.assertRaises(ValueError):
                inspect(wrong)
        for key, value in batch.items():
            wrong = dict(batch)
            wrong.pop(key)
            with self.assertRaisesRegex(ValueError, key):
                inspect(dict(error=None, batches=[wrong]))
            wrong[key] = int(value) if type(value) is bool else (1 if value == 0 else 0)
            with self.assertRaisesRegex(ValueError, key):
                inspect(dict(error=None, batches=[wrong]))
        for fields in (dict(strategy="concave-paired"), dict(strategy="plateau2-meeting"),
                       dict(reason="capacity"), dict(eligible=False), dict(fallback=True),
                       dict(inverse=True), dict(plus=False)):
            with self.assertRaises(ValueError):
                inspect(dict(error=None, batches=[dict(batch, **fields)]))

    def test_relabelled_cumulative_schedule_is_rejected(self):
        old = dict(first_batch(), strategy="plateau2-meeting", rows=7, pairs=6, sources=3, targets=3,
                   rounds=19, events=27, seeks=23, edges=20)
        with self.assertRaisesRegex(ValueError, "rounds"):
            probe.inspect(capture(old), "plateau2-meeting", "meeting-third", False)

    def test_restart_cannot_replace_the_requested_worker(self):
        for start in (2, True):
            worker = Mock()
            worker.ask.return_value = (dict(status="ok", start=start), b"")
            with patch.object(probe.paired_subset, "parser"), patch.object(
                    probe.paired_subset, "connect", return_value=nullcontext((worker, None))):
                with self.assertRaisesRegex(ValueError, "restarted"):
                    probe.exercise(Path("."), 18, "ids", Path("unused"), "plateau2-paired", False)

    def test_evidence_requires_unique_fields_and_matching_id_counts(self):
        first = next(probe.cases())
        answer = json.dumps(probe.CASES[first[0], first[1]].answer())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            probe.answer('{"results":{"bindings":[]},' + answer[1:])
        worker = Mock()
        for count in (True, None, sum(first[-1].values()) + 1):
            worker.ask.return_value = (dict(status="ok", start=1, id_rows=count), answer)
            with patch.object(probe, "cases", return_value=[first]), patch.object(
                    probe.paired_subset, "connect", return_value=nullcontext((worker, None))):
                with self.assertRaisesRegex(ValueError, "ID cardinality"):
                    probe.exercise(Path("."), 18, "ids", Path("unused"), "plateau2-paired", False)

    def test_traced_session_cannot_silently_skip_inspection(self):
        worker = Mock()
        for mode in ("ids", "http"):
            with patch.object(probe.paired_subset, "parser"), patch.object(
                    probe.paired_subset, "connect", return_value=nullcontext((worker, None))):
                with self.assertRaisesRegex(ValueError, "capture"):
                    probe.exercise(Path("."), 18, mode, Path("unused"), "plateau2-paired", True)
        worker.ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
