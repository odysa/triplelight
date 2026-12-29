"""Independent tiny nested-loop SPARQL bags, adversarial corruption and a high-degree slice."""
import hashlib
from itertools import groupby, product
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as v

MAX = 2**64 - 1
COLUMNS = ("left", "center", "right")
GRAPH = [
    (0, 7, 0), (0, 7, 3), (0, 7, 4), (0, 8, 1), (0, 8, 2),
    (1, 7, 0), (1, 7, 3), (1, 8, 1), (1, 8, 4), (2, 7, 3),
    (3, 8, 1), (4, 7, 5), (5, 8, 0), (MAX, 7, MAX), (MAX, 8, 2)
]


def little(*items):
    return struct.pack("<" + "Q" * len(items), *items)


def bag(graph, shape, p, q):
    """Enumerate actual assignments, allowing self-pairs, equal values and both permutations."""
    matches = []
    for s, a, o in graph:
        for t, b, u in graph:
            if a == p and b == q:
                if shape == "in_star" and o == u:
                    matches.append((s, o, t))
                if shape == "out_star" and s == t:
                    matches.append((o, s, u))
                if shape == "path" and o == t:
                    matches.append((s, o, u))
    return sorted(matches, key=lambda row: (row[1], row[0], row[2]))


def certificate(rows):
    out = bytearray()
    for c, group in groupby(rows, lambda row: row[1]):
        data = list(group)
        a = sorted({x for x, _, _ in data})
        b = sorted({y for _, _, y in data})
        if len(a) * len(b) != len(data):
            raise AssertionError("nested-loop product mismatch")
        out.extend(little(c, len(a), len(b), 0, *a, *b))
    return bytes(out)


def packed(rows):
    return b"".join(little(*row) for row in rows)


class Test(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(dir=HERE)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.spo = self.root / "SPO"
        self.cert = self.root / "cert"
        self.rows = self.root / "rows"

    def tearDown(self):
        self.assertEqual(list(self.root.glob("rectpair-*")), [])

    def make(self, shape="out_star", p=7, q=8, graph=GRAPH):
        answers = bag(graph, shape, p, q)
        data = packed(sorted(graph))
        self.spo.write_bytes(data)
        self.cert.write_bytes(certificate(answers))
        args = v.options(["--spo", str(self.spo), "--cert", str(self.cert),
                          "--shape", shape, "--predicates", str(p), str(q),
                          "--count", str(len(answers)), "--sha256", hashlib.sha256(data).hexdigest(),
                          "--scratch", str(self.root), "--chunk", "3"])
        return args, answers

    def check_slice(self, args, answers, offset, limit, projection=COLUMNS):
        args.slice = offset, limit
        args.rows = self.rows
        args.project = projection
        indices = [COLUMNS.index(k) for k in projection]
        selected = [tuple(row[k] for k in indices) for row in answers[offset:offset + limit]]
        self.rows.write_bytes(packed(selected))
        result = v.verify(args)
        self.assertEqual(result["slice"]["returned"], len(selected))
        self.assertEqual(result["count"], len(answers))
        return result

    def test_all_two_vertex_two_predicate_graphs_in_memory(self):
        # Exercise the center merge and rank logic on all 256 simple graphs.
        # The tests below independently exercise the real disk and scratch readers.
        from types import SimpleNamespace
        from io import BytesIO

        def memory(data):
            src = BytesIO(data)
            def end():
                self.assertEqual(src.read(), b"")
                return {}
            return SimpleNamespace(take=src.read, end=end)

        universe = list(product((0, MAX), (7, 8), (0, MAX)))
        checks = 0
        for code in range(256):
            graph = [row for i, row in enumerate(universe) if code & (1 << i)]
            for shape, p, q in product(("out_star", "path", "in_star"), (7, 8), (7, 8)):
                truth = bag(graph, shape, p, q)
                left = [(o, s) if shape != "out_star" else (s, o) for s, a, o in graph if a == p]
                right = [(u, t) if shape == "in_star" else (t, u) for t, b, u in graph if b == q]
                roles = [iter(sorted((c << 64) + leaf for c, leaf in arm)) for arm in (left, right)]
                offset, limit = code % (len(truth) + 1), 1 + code % 5
                args = SimpleNamespace(slice=(offset, limit), project=("right", "left"), count=len(truth))
                selected = [(b, a) for a, _, b in truth[offset:offset + limit]]
                result = v.compare(args, SimpleNamespace(bits=64, records=len(graph)), roles,
                                   memory(certificate(truth)), memory(packed(selected)))
                self.assertEqual(result["count"], len(truth))
                checks += 1
        self.assertEqual(checks, 3072)

    def test_orientations_orders_and_predicate_reuse(self):
        for shape, p, q in product(("in_star", "out_star", "path"), (7, 8), (7, 8)):
            with self.subTest(shape=shape, p=p, q=q):
                args, answers = self.make(shape, p, q)
                result = self.check_slice(args, answers, 0, 128)
                self.assertEqual(result["centers"]["matched"], len({row[1] for row in answers}))
                self.assertEqual(result["source"]["passes"], 1 if shape == "in_star" else 2)
                incoming = {"in_star": {p, q}, "out_star": set(), "path": {p}}[shape]
                self.assertEqual(result["scratch"]["peak_bytes"],
                                 16 * sum(a in incoming for _, a, _ in GRAPH))

    def test_zero_and_max_ids_and_predicates(self):
        graph = [(0, MAX, MAX), (0, 0, MAX), (MAX, MAX, 0), (MAX, 0, 0)]
        for shape in v.INCOMING:
            args, answers = self.make(shape, MAX, 0, graph)
            self.check_slice(args, answers, 0, 2)
            self.assertEqual(len(answers), 2)

    def test_projection_bag_and_order(self):
        args, answers = self.make("in_star", 7, 7)
        for fields in [("center",), ("left", "right"), ("right", "left", "center")]:
            self.check_slice(args, answers, 0, len(answers), fields)
        self.check_slice(args, answers, 0, len(answers), ("center",))
        self.assertGreater(len(answers), len({r[1] for r in answers}))
        self.rows.write_bytes(packed([(c,) for c in sorted({r[1] for r in answers})]))
        with self.assertRaises(ValueError):
            v.verify(args)

    def test_offset_inside_across_and_after(self):
        args, answers = self.make()
        for offset, limit in [(0, 0), (1, 2), (1, 7), (3, 5), (5, 5), (9, 11),
                              (len(answers), 2), (MAX + 1, 4)]:
            self.check_slice(args, answers, offset, limit)
        self.rows.write_bytes(little(1, 2, 3))
        with self.assertRaisesRegex(ValueError, "extra"):
            v.verify(args)

    def test_hdt_mapping_path(self):
        # Shared IDs 1..2. Source-only 3..5. Object-only raw 3..7 is stored as 8..12.
        graph = [(1, 7, 8), (2, 7, 1), (3, 7, 12), (3, 8, 8),
                 (5, 7, 1), (1, 8, 9), (1, 8, 12)]
        args, answers = self.make("path", graph=graph)
        args.domain = [2, 5, 7]
        result = self.check_slice(args, answers, 0, 12)
        self.assertEqual(answers, [(2, 1, 9), (2, 1, 12), (5, 1, 9), (5, 1, 12)])
        self.assertEqual(result["scratch"]["peak_bytes"], 4 * 8)
        self.assertEqual(result["centers"], dict(matched=1, left_only=2, right_only=1))
        for bad in (0, 3, 4, 5, 6, 7, 13, MAX):
            broken, _ = self.make("in_star", 7, 7, [(1, 7, bad)])
            broken.domain = [2, 5, 7]
            with self.assertRaisesRegex(ValueError, "HDT role"):
                v.verify(broken)

    def test_absent_centers_and_empty_sides(self):
        for graph in [[], [(9, 7, 1)], [(9, 8, 1)], [(3, 7, 4), (2, 8, 3), (9, 8, 7)]]:
            args, answers = self.make(graph=graph)
            self.assertEqual(answers, [])
            self.check_slice(args, answers, 0, 17)
            self.cert.write_bytes(little(3, 1, 0, 0, 4))
            with self.assertRaisesRegex(ValueError, "extra"):
                v.verify(args)

    def test_missing_duplicate_reordered_and_extra_center(self):
        args, _ = self.make()
        data = self.cert.read_bytes()
        cut = 32 + 5 * 8
        for damaged in (data[:cut], data[cut:], data[cut:] + data[:cut], data + data[:cut],
                        data[:cut] + data, data + b"x", data[:-1], data[:23]):
            self.cert.write_bytes(damaged)
            with self.assertRaises(ValueError):
                v.verify(args)

    def test_same_count_wrong_endpoints_headers_and_order(self):
        graph = [(1, 7, 2), (1, 7, 3), (1, 8, 4), (1, 8, 5)]
        args, _ = self.make(graph=graph)
        for damaged in [
            (1, 2, 2, 0, 2, 3, 4, 6), (1, 2, 2, 0, 2, 2, 4, 5),
            (1, 2, 2, 0, 3, 2, 4, 5), (1, 2, 2, 0, 4, 5, 2, 3),
            (1, 1, 4, 0, 2, 3, 4, 5, 6), (1, 2, 2, 1, 2, 3, 4, 5),
            (1, MAX, 2, 0), (1, 0, 1, 0, 4), (1, 1, 0, 0, 2)
        ]:
            self.cert.write_bytes(little(*damaged))
            with self.assertRaises(ValueError):
                v.verify(args)

    def test_bad_count_and_projected_rows(self):
        args, answers = self.make("path")
        self.check_slice(args, answers, 0, 4)
        self.assertEqual(len(self.rows.read_bytes()), 4 * 24)
        self.rows.write_bytes(packed(list(reversed(answers[:4]))))
        with self.assertRaisesRegex(ValueError, "slice row"):
            v.verify(args)
        self.rows.write_bytes(packed(answers[:4]))
        args.count += 1
        with self.assertRaisesRegex(ValueError, "COUNT"):
            v.verify(args)

    def test_spo_digest_sorted_unique_and_complete(self):
        args, _ = self.make("in_star")
        data = self.spo.read_bytes()
        for broken in (data + b"1", data[:24] + data, data[24:] + data[:24], data + little(MAX, 9, MAX)):
            self.spo.write_bytes(broken)
            with self.assertRaises(ValueError):
                v.verify(args)

    def test_run_budget_and_slice_bounds(self):
        args, _ = self.make("path", graph=[(i, 7, 2) for i in range(1 + v.MAX_RUNS)])
        args.chunk = 1
        with self.assertRaisesRegex(ValueError, "too many"):
            v.verify(args)
        args.rows, args.slice = self.rows, [0, 65537]
        with self.assertRaisesRegex(ValueError, "slice bounds"):
            v.verify(args)

    def test_skew_and_repeated_predicate_one_spool(self):
        args, _ = self.make("in_star", 7, 7, graph=[])
        n = 4097
        data = packed((i, 7, 1) for i in range(1, n + 1))
        self.spo.write_bytes(data)
        self.cert.write_bytes(little(1, n, n, 0) + little(*range(1, n + 1)) * 2)
        args.domain = [1, n, 1]
        args.chunk = 509
        args.sha256 = hashlib.sha256(data).hexdigest()
        args.count = n * n
        args.rows = self.rows
        args.slice = [n * n - 2, 8]
        self.rows.write_bytes(little(n, 1, n - 1, n, 1, n))
        result = v.verify(args)
        self.assertEqual(result["count"], 16785409)
        self.assertEqual(result["list_entries"], 2 * n)
        self.assertEqual(result["scratch"]["peak_bytes"], n * 8)
        self.assertEqual(result["scratch"]["runs"], 9)


if __name__ == "__main__":
    unittest.main()
