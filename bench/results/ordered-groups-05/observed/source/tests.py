"""Offline tests only. No engine, compiler, network access or benchmark timers."""

import csv
import itertools
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnostics
import generate
import grade
import truth
import verify


def setUpModule():
    global DATA
    scratch = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(scratch.cleanup)
    DATA = Path(scratch.name) / "data"
    generate.write(DATA, generate.payload())


class Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary, cls.requests, refs = grade.inputs(DATA)
        cls.expected = {r["name"]: r for r in refs}
        with (DATA / "diagnostics.tsv").open() as source:
            cls.stats = {row["name"]: row for row in csv.DictReader(source, delimiter="\t")}
        cls.graph = truth.Graph((DATA / "graph.nt").read_bytes())

    @classmethod
    def body(cls, name):
        q = truth.parse(cls.requests[name])
        rows, _ = truth.answer(cls.graph, q)
        return b"".join(truth.encoded(rows, q.columns))

    def test_rebuild_all(self):
        files = {
            str(path.relative_to(DATA)): path.read_bytes() for path in DATA.rglob("*") if path.is_file()
        }
        pairs = verify.verify_inputs(files)
        self.assertEqual(pairs["fold"], {(2, 4), (3, 4), (4, 4)})
        for profile in ("ridge", "dense"):
            self.assertEqual(pairs[profile], {(2, 3), (3, 4)})
        with self.assertRaisesRegex(ValueError, "generated inputs"):
            verify.verify_inputs(dict(files, extra=b"altered"))

    def test_guarded_suffixes(self):
        self.assertEqual(verify.segments.exhaust(), 19841)
        for invalid in ([], [(0, 0)] * 129):
            with self.assertRaisesRegex(ValueError, "active bits"):
                verify.segments.forbidden(invalid, 0)

    def test_classpath(self):
        names = verify.read_manifest(verify.HERE / "arq-classpath.sha256")
        folder = DATA / "jars"
        with patch.object(verify, "file_hash", side_effect=lambda path: names[path.name]):
            expected = verify.os.pathsep.join(str(folder.absolute() / n) for n in names)
            self.assertEqual(verify.classpath(folder), expected)
        with patch.object(verify, "file_hash", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "wrong jar"):
                verify.classpath(folder)

    def test_patch_context(self):
        hunk = b"@@ -1 +1 @@\n-a\n+b\n"
        self.assertEqual(verify.patch.apply_hunks(b"a\n", hunk), b"b\n")
        for original in (b"", b"c\n"):
            with self.assertRaises(ValueError):
                verify.patch.apply_hunks(original, hunk)

    def test_geometry_mutation(self):
        swapped = dict(self.requests, foldlate=self.requests["foldok"])
        with self.assertRaisesRegex(ValueError, "full-key exchange"):
            verify.pairs.certificate(self.graph, swapped, "fold")

    def test_wire_format(self):
        for name in self.expected:
            with self.subTest(name=name):
                row = self.expected[name]
                raw = self.body(name)
                self.assertEqual(len(raw), int(row["body_bytes"]))
                self.assertEqual(grade.compare(b"\n" + raw + b" ", row), row["sha256"])

    def test_paired_order_and_late_first_errors(self):
        for prefix, first in dict(ridge=16352, fold=8132, dense=20346, edge=254, knot=11).items():
            base, late = prefix + "ok", prefix + "late"
            a, b = (grade.typed(self.body(n), ("g", "a", "b")) for n in (base, late))
            self.assertEqual(Counter(a), Counter(b))
            self.assertEqual(len(a), len(b))
            self.assertEqual(next(i for i, (x, y) in enumerate(zip(a, b)) if x != y), first)
            self.assertEqual(self.stats[late]["first_wrong"], str(first))
            self.assertEqual(self.stats[late]["strict_crossings"], "1")
            with self.assertRaisesRegex(ValueError, "ordered typed answer mismatch"):
                grade.compare(self.body(base), self.expected[late])

    def test_closed_form_timed_answers(self):
        # Hand calculation independent of the RDF, path traversal and parsed queries.
        for prefix, ns, tiers in (("ridge", "re", 8), ("fold", "fd", 4), ("dense", "de", 8)):
            for late in (False, True):
                name = prefix + ("late" if late else "ok")
                base = "urn:ox:" + ns + ":"
                expected = []
                for g in range(8):
                    for a in range(tiers):
                        order = list(range(16))
                        if late and (g, a) == (7, tiers - 1):
                            order[-2:] = [15, 14]
                        for b in order:
                            copies = {
                                "ridge": 16,
                                "fold": 2 * (1 + 2 * g),
                                "dense": 24 if b < 6 else 21 if b < 14 else 3,
                            }[prefix]
                            values = (base + f"g{g:02d}", base + f"a{a:02d}", base + f"b{b:02d}")
                            expected.extend([values] * copies)
                n, digest = truth.commitment(expected, ("g", "a", "b"))
                self.assertEqual(
                    (n, digest), (int(self.expected[name]["body_bytes"]), self.expected[name]["sha256"])
                )

    def test_completion_protocol_in_memory(self):
        # A two-answer unit fixture checks receipt parsing. No engine is invoked.
        refs = [self.expected[k] for k in ("knotdup", "knotflip")]
        sample = self.summary | {"cases": len(refs)}
        root = Path("in-memory")
        bodies = {root / "answers" / (r["name"] + ".json"): self.body(r["name"]) for r in refs}
        table = "name\tstatus\tbytes\tsha256\n"
        for path, body in bodies.items():
            table += f"{path.stem}\tok\t{len(body)}\t{grade.sha(body)}\n"
        marker = "ARQ 5.4.0\t{}\t{}\t2\t{}\n".format(
            sample["graph_sha256"], sample["requests_sha256"], grade.sha(table.encode())
        )
        files = bodies | {root / "complete": marker.encode(), root / "status.tsv": table.encode()}
        with (
            patch.object(grade, "inputs", return_value=(sample, {}, refs)),
            patch.object(Path, "iterdir", return_value=list(bodies)),
            patch.object(grade, "read", side_effect=files.__getitem__),
        ):
            self.assertTrue(grade.grade(DATA, root, True)["ok"])
            files[root / "complete"] += b"x"
            self.assertFalse(grade.grade(DATA, root, True)["ok"])
            files[root / "complete"] = marker.encode()
            files[root / "status.tsv"] = table.replace("ok", "timeout").encode()
            self.assertFalse(grade.grade(DATA, root, True)["ok"])
            files[root / "status.tsv"] = table.encode()
            files[root / "answers" / "knotflip.json"] = bodies[root / "answers" / "knotdup.json"]
            result = grade.grade(DATA, root, True)
            self.assertFalse(result["ok"])
            self.assertEqual(set(result["failures"]), {"knotflip"})

    def test_sequence_and_type_corruption(self):
        row = self.expected["knotlate"]
        raw = self.body("knotlate")
        value = json.loads(raw)
        rows = value["results"]["bindings"]
        corrupt = [
            raw.replace(b'"uri"', b'"literal"', 1),
            raw.replace(b'"vars":', b'"vars":[],"vars":', 1),
            raw.replace(b'"g","a"', b'"a","g"', 1),
            raw.replace(b'"type":"uri"', b'"type":"uri","lang":"en"', 1),
            raw.replace(b'"type":"uri"', b'"type":NaN', 1),
            raw.replace(b'"g":{', b'"x":{', 1),
            raw.replace(b"urn:ox:kt:g", b"urn:ox:kt:z", 1),
        ]
        rows.pop()
        corrupt.append(truth.compact(value))
        for malformed in corrupt:
            self.assertNotEqual(malformed, raw)
            with self.assertRaises(ValueError):
                grade.compare(malformed, row)

    def test_pages_and_ties(self):
        self.assertEqual(self.body("knotlate"), self.body("knottwin"))
        self.assertNotEqual(self.body("knotok"), self.body("knotlate"))
        self.assertEqual(self.stats["lextrap"]["first_wrong"], "64")
        self.assertEqual(self.stats["tilefull"]["mixed"], "0")
        self.assertGreater(int(self.stats["tilefull"]["strict_crossings"]), 0)
        for name, values in {
            "knotdup": [0, 0, 0, 0, 0, 2],
            "knotflip": [0, 0, 2, 2, 2, 0],
            "knotempty": [],
            "ridgewin": [13] * 3 + [14] * 6,
            "ridgeinv": [13] * 3 + [15] * 6,
            "foldtail": [14] * 3,
        }.items():
            got = grade.typed(self.body(name), ("g", "a", "b"))
            self.assertEqual([int(row[2][-2:]) for row in got], values)

    def test_trace_contract(self):
        for row in self.expected.values():
            for key in "WFMUVX":
                lines = json.loads(row["markers_" + key])
                self.assertEqual(not lines, row["category"] == "page")
                for line in lines:
                    re.compile(line)
        ridge = json.loads(self.expected["ridgeok"]["markers_X"])
        self.assertEqual(
            ridge,
            [
                "BRIDGE190 Bits Few 0 1 131072 64 128 8192 0 1024 16384 1024 0 1",
                "GROUP253 observed rows=16384 matches=1024 encoded=1152 inner=128 runs=1024 mixed=8",
            ],
        )
        for arm in ("V", "X"):
            late = json.loads(self.expected["ridgelate"]["markers_" + arm])
            self.assertEqual(late[1], "BRIDGE190 fallback")
            self.assertIsNone(re.fullmatch(late[2], ridge[-1]))
        for key in ("V", "X"):
            self.assertEqual(
                json.loads(self.expected["guardwide"]["markers_" + key])[1], "BRIDGE190 fallback"
            )
        self.assertEqual(self.stats["edgeok"]["ny"], "128")
        self.assertEqual(self.stats["guardwide"]["inner"], "129")

    def test_positive_path_and_multiple_walks(self):
        q = truth.parse(self.requests["knotok"])
        original, n = truth.answer(self.graph, q)
        # The relay self-loop and alternative two-edge walk supply no extra
        # witnesses. Deleting them leaves the same support and ordered answer.
        nodes = (DATA / "graph.nt").read_bytes().splitlines(True)
        direct = truth.Graph(b"".join(line for line in nodes if b":relay>" not in line))
        self.assertEqual(truth.answer(direct, q), (original, n))
        with self.assertRaisesRegex(ValueError, "duplicate RDF triple"):
            truth.Graph(nodes[0] + nodes[0])
        with self.assertRaisesRegex(ValueError, "positive path"):
            truth.parse(self.requests["knotok"].replace(">+", ">*"))

    def test_all_three_by_three_supports(self):
        # Duplicates, holes, both directions, ties in either or both orders.
        grids = ((0, 1, 2), (0, 0, 1), (1, 0, 1))
        pairs = list(itertools.product(range(3), repeat=2))
        for mask in range(1, 512):
            active = [pair for i, pair in enumerate(pairs) if mask & (1 << i)]
            for heights, values in itertools.product(grids, repeat=2):
                for dh, db in itertools.product((-1, 1), repeat=2):
                    expanded = [
                        (dh * heights[i], db * values[j])
                        for i, j in active
                        for _ in range(1 + (i + 2 * j) % 3)
                    ]
                    answer = [b for _, b in sorted(expanded)]
                    self.assertEqual(
                        diagnostics.inversions(set(expanded)) == 0, answer == sorted(answer)
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
