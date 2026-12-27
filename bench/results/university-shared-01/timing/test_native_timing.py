"""No native calls, graph generation or measurements. Run beside the public observations."""

from collections import Counter
from itertools import product
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
N = runpy.run_path(str(HERE / "native_timing.py"))
M = runpy.run_path(str(HERE / "measure.py"))
A = runpy.run_path(str(HERE / "check_answers.py"))
R = N["R"]
END = R["END"]


class Oracle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = {(1, 4, 2), (2, 4, 1), (1, 7, 2), (2, 7, 3), (1, 4, 3), (3, 4, 1), (5, 7, 1)}
        labels = [4, 7]

        def columns(i, j):
            return [
                sorted(row[i] * A["BASE"] + row[j] for row in cls.facts if row[1] == p)
                for p in labels
            ]

        cls.graph = labels, columns(0, 2), columns(2, 0)

    def test_all_orders_misses_and_boundaries(self):
        for order in R["ORDERS"]:
            triples = sorted(tuple(row["SPO".index(k)] for k in order) for row in self.facts)
            for target in product((0, 1, 2, 3, 4, 5, 7, END), repeat=3):
                kept = [row for row in triples if row >= target]
                for op, n in (("seek", 1), ("scan", 17)):
                    actual = A["answer"](self.graph, op, order, target)
                    self.assertEqual(actual, [v for row in kept[:n] for v in row])
                for k in range(4):
                    count = sum(row[:k] == target[:k] for row in triples)
                    self.assertEqual(A["answer"](self.graph, f"prefix{k}", order, target), [count])

    def test_local_positions_and_absent_keys(self):
        for role, p in enumerate(self.graph[0]):
            for order in ("SO", "OS"):
                rows = sorted(
                    tuple(row["SPO".index(k)] for k in order) for row in self.facts if row[1] == p
                )
                for j, pair in enumerate(rows):
                    self.assertEqual(A["answer"](self.graph, "at", order, [role, j]), list(pair))
                for key in product((0, 1, 2, 3, 4, 5, END), repeat=2):
                    got = A["answer"](self.graph, "lower", order, [role, *key])
                    self.assertEqual(got, [sum(v < key for v in rows)])

    def test_intersections_are_subject_sets(self):
        for bounds in ((0, END), (1, 2), (2, 5), (END - 1, END)):
            for filters in product(((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (1, END)), repeat=3):
                want = {
                    s
                    for s, _, _ in self.facts
                    if bounds[0] <= s < bounds[1]
                    and all((s, self.graph[0][p], o) in self.facts for p, o in filters)
                }
                args = [*bounds, *(v for pair in filters for v in pair)]
                self.assertEqual(A["answer"](self.graph, "intersection", "S", args), [len(want)])

    def test_scan_cap_with_interleaved_predicates(self):
        labels = (4, 7, 9)
        facts = [(s, p, 51 - s) for p in labels for s in range(1, 51)]

        def columns(i, j):
            return [sorted(t[i] * A["BASE"] + t[j] for t in facts if t[1] == p) for p in labels]

        graph = labels, columns(0, 2), columns(2, 0)
        for order in R["ORDERS"]:
            rows = sorted(tuple(t["SPO".index(k)] for k in order) for t in facts)
            for start in (0, 46, 109, 141):
                actual = A["answer"](graph, "scan", order, rows[start])
                self.assertEqual(actual, [v for row in rows[start : start + 17] for v in row])

    def test_wrong_expected_answer(self):
        q = dict(id="0", operation="seek", order="SPO", arguments="1 4 2", expected="1 4 3")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            A["verify"](self.graph, [q])


class ReaderProtocol(unittest.TestCase):
    def test_preflight_order_and_values(self):
        panel, paths = N["panel"](HERE)
        self.assertEqual(len(panel.splitlines()), 4542)
        self.assertEqual(len(paths), 4608)
        self.assertEqual(panel.splitlines()[0], "0 p1_perturb pre2 2 4 94848 1927208 2 | 1 1 0 0")
        for a, (wire, live, _) in R["catalog"](HERE.parent)[0].items():
            header = f"IMAGE {wire} {live} 9720000"
            counts = [
                "JOIN " + str(i) + " " + " ".join(map(str, row.values()))
                for (arm, i), row in paths.items()
                if arm == a
            ]
            lines = [header, *sorted(counts, key=lambda s: int(s.split()[1])), "OK 4542"]
            N["check_output"](a, (None, wire, live), paths, lines)
            for bad in (
                lines[:-1],
                lines[:1] + [lines[1] + " 0"] + lines[2:],
                lines[:1] + lines[2:],
            ):
                with self.assertRaisesRegex(ValueError, "preflight"):
                    N["check_output"](a, (None, wire, live), paths, bad)

    def test_schedule(self):
        jobs = list(M["schedule"](R))
        self.assertEqual(len(set(jobs)), 64)
        self.assertEqual(
            Counter((a, t) for _, _, a, t in jobs), {(a, m): 8 for a in R["LAYOUTS"] for m in (0, 1)}
        )
        self.assertEqual(jobs[0], (0, 0, "shared", False))
        self.assertEqual(jobs[8], (1, 0, "standalone", True))

    def test_truncated_or_shifted_observations(self):
        header = "IMAGE 1 2 3"
        lines = [
            header,
            "OPEN 13 21 0",
            "Q 0 4 0 7 6",
            *(f"SWEEP {j} {10 + j}" for j in range(4)),
            "OK 1",
        ]
        opened, ticks = M["parse"](lines, header, 1, False)
        self.assertEqual((opened["sweep3_ns"], ticks), (13, [[4, 0, 7, 6]]))
        for i, invalid in ((0, "IMAGE 1 3 3"), (2, "Q 1 1 2 3 4"), (4, "SWEEP 1 0"), (-1, "OK 0")):
            bad = list(lines)
            bad[i] = invalid
            with self.assertRaises(ValueError):
                M["parse"](bad, header, 1, False)
        with self.assertRaises(ValueError):
            M["parse"](["BASE", "RAW", "LIVE", header], header, 1, True)

    def test_reject_wrong_profile(self):
        for profile in ("small", "reordered"):
            with self.assertRaisesRegex(ValueError, "observed"):
                N["frames"](HERE, dict(profile=profile), "unused")


if __name__ == "__main__":
    unittest.main()
