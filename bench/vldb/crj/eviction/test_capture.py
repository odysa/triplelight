"""Independent checks of clipped private certificate recording."""
import gzip
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ..oracle.graph import Graph, offline
from ..oracle.cut import Certificate
from .batches import ranges, schedules
from ..oracle.replay import simulate
from .capture import _file, _inspect, _write, read


class CaptureChecks(unittest.TestCase):
    def test_every_clipped_cell_matches_complete_search(self):
        graph = Graph(range(6), [(1, 2), (2, 3), (2, 4), (3, 1), (3, 0), (4, 4)])
        rows = list(product(range(7), repeat=2))
        for inverse, plus in product((False, True), repeat=2):
            ref = offline(graph, rows, plus, inverse)
            for cap in (0, 1, 2, 5, 8, 12):
                trace = simulate(graph, rows, plus, inverse, "paired")
                checked = sum(e[5] <= cap for e in trace["events"])
                records, counts = _inspect(graph, trace, cap)
                self.assertEqual(counts["events_replayed"], checked)
                self.assertLessEqual(checked, counts["events_inspected"])
                for s, t, truth, direct, joined in records:
                    self.assertEqual(truth, ref.decisions[s, t])
                    for x in range(cap + 1):
                        for y in range(cap - x + 1):
                            self.assertEqual(direct.decided(x, y), ref.one_sided[s, t].decided(x, y))
                            self.assertEqual(joined.decided(x, y), ref.meeting[s, t].decided(x, y))

    def test_capacity_obstructions_and_replay(self):
        rows = [(1, 1), (1, 2)]
        certs = dict.fromkeys(rows, Certificate.witnesses(1, 2))
        log = schedules(rows, certs, [False, False], True)
        self.assertEqual(len(log), 4)
        for sample in log:
            self.assertEqual(sample["strict"]["virtual"]["served"], 2)
        certs[1, 2] = Certificate.witnesses(513, 513)
        cost = ranges(rows, certs)
        self.assertEqual(cost["min_slots_floor"], 513)
        for sample in cost["capacities"]:
            self.assertEqual(sample["first"], 1)
            self.assertIsNone(sample["whole"])

    def test_in_scope_change_rejected(self):
        graph = Graph([0, 1], [(0, 1)])
        trace = simulate(graph, [(0, 1)], True, False, "paired")
        trace["events"][0][6] = None
        with self.assertRaisesRegex(ValueError, "bounded event replay"):
            _inspect(graph, trace, 1)

    def test_private_round_trip_and_truncation(self):
        graph = Graph([1, 2, 3], [(1, 2), (2, 3)])
        rows = [(1, 3), (2, 2), (3, 2)]
        full = offline(graph, rows, True, False)
        trace = simulate(graph, rows, True, False, "paired")
        records, _ = _inspect(graph, trace, 10)
        headers = [dict(strategy=s, id="small/1", capacity=10, pairs=len(rows))
                   for s in ("paired", "meeting")]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            receipts = _write(root, headers, records)
            for expected, certs in zip(receipts, (full.one_sided, full.meeting)):
                path = _file(root, expected)
                header, decoded, stored, truth = read(path)
                self.assertEqual(header, expected)
                self.assertEqual(decoded, rows)
                self.assertEqual(stored, certs)
                self.assertEqual(truth, [True, False, False])
                lines = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
                path.write_bytes(gzip.compress(b"".join(lines[:-1])))
                with self.assertRaisesRegex(ValueError, "wrong private case"):
                    read(path)
