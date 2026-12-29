"""Offline differential tests on immutable data, including deliberately bad controls."""

import csv
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from itertools import repeat
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnostics
import generate
import grade
import truth
import verify
import patch as revision


def arithmetic(name):
    """Closed forms for the six primary bags and their exact visible sequences."""
    prefix = "urn:wt:" + name[:2] + ":"
    rows = []

    def add(g, a, b, n):
        item = (prefix + f"g{g:02d}", prefix + f"a{a:02d}", prefix + f"b{b:02d}")
        rows.extend(repeat(item, n))

    if name.startswith("stride"):
        for g in range(8):
            for a in range(g % 2, 8, 2):
                for i, n in enumerate((1, 3, 8, 24, 64, 96, 158, 158)):
                    replace = name == "stridelate" and (g, a) == (7, 7) and i >= 6
                    add(g, a, 2 * (13 - i if replace else i) + (g // 2) % 2, n)
    elif name.startswith("fringe"):
        for g in range(16):
            for a in range(4):
                for b, n in [
                    (0, 10),
                    (3, 10),
                    (6, 5),
                    (7, 5),
                    (9, 5),
                    (10, 5),
                    (12, 40),
                    (15, 10),
                    (16, 5),
                    (17, 5),
                ]:
                    add(g, a, b, n)
                tail = [(18, 45), (21, 45)]
                if name == "fringelate" and (g, a) == (15, 3):
                    tail = [(18, 36), (21, 9), (18, 9), (21, 36)]
                for b, n in tail:
                    add(g, a, b, n)
    elif name == "singleok":
        for g in range(16):
            for j in range(127):
                add(g, j // 8, j % 8, 8)
    elif name == "tightwide":
        for g in range(8):
            for a in range(g % 2, 8, 2):
                for b, n in enumerate((1, 3, 5, 9, 17, 33, 65, 121) * 2):
                    add(g, a, b, n)
        add(7, 8, 15, 121)
    else:
        raise ValueError("unknown primary")
    return rows


def copies(keys, layout):
    if layout == 2:
        # Interleave occurrences instead of keeping equal keys together.
        return [v for i in range(max(keys.values())) for v in sorted(keys) if keys[v] > i]
    return sorted(keys.elements(), reverse=layout == 1)


def hit_words(left, right, masks, layout):
    """Admissible endpoint and witness orders, independent of store IDs."""

    def sort_side(side):
        def key(v):
            return (side[v][0], min(side[v][1]), v) if layout == 2 else v

        return {v: i for i, v in enumerate(sorted(side, key=key, reverse=layout == 1))}

    xs, ys = sort_side(left), sort_side(right)
    roots_left = len(xs) < len(ys)

    def order(pair):
        x, y = pair
        return (ys[y], xs[x]) if roots_left else (xs[x], ys[y])

    for x, y in sorted(((x, y) for x in xs for y in masks[x]), key=order):
        g, hs = left[x]
        a, bs = right[y]
        h = copies(hs, layout)
        b = copies(bs, layout)
        if roots_left:
            yield [(g, a, u, v) for u in h for v in b]
        else:
            yield [(g, a, u, v) for v in b for u in h]


def packed(words, weight):
    records = []
    weighted = pushes = 0

    def append(key, n):
        if records and records[-1][0] == key:
            records[-1][1] += n
        else:
            records.append([key, n])

    for cell in words:
        if weight and len(set(cell)) == 1:
            weighted += 1
            pushes += 1
            append(cell[0], len(cell))
        else:
            pushes += len(cell)
            for key in cell:
                append(key, 1)
    return records, weighted, pushes


def marker_and_digest(records):
    distinct = {value for key, n in records for value in key}
    passes = 0
    for col in range(3, -1, -1):
        before = records.copy()
        records.sort(key=lambda r: r[0][col])
        passes += int(before != records)
    rows = [r for (g, a, h, b), n in records for r in repeat((g, a, b), n)]
    line = (
        f"ORDERED223 packed rows={len(rows)} runs={len(records)} keys=4 "
        f"distinct={len(distinct)} varying=4 passes={passes}"
    )
    return line, truth.commitment(rows, ("g", "a", "b"))[1]


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.data = Path(scratch.name) / "data"
        cls.files = generate.payload()
        generate.write(cls.data, cls.files)
        cls.summary, cls.queries, rows = grade.inputs(cls.data)
        cls.refs = {r["name"]: r for r in rows}
        with (cls.data / "diagnostics.tsv").open() as src:
            cls.stats = {r["name"]: r for r in csv.DictReader(src, delimiter="\t")}

    def test_rebuild(self):
        files = self.files
        self.assertEqual(self.refs, verify.verify_inputs(files))
        actual = {str(p.relative_to(self.data)) for p in self.data.rglob("*") if p.is_file()}
        self.assertEqual(set(files), actual)
        for name, raw in files.items():
            self.assertEqual((self.data / name).read_bytes(), raw, name)

    def test_inputs_and_revision_integrity(self):
        for name in ("queries/stridelate.rq", "graph.nt", "requests.tsv", "expected.tsv", "manifest.json"):
            bad = self.files | {name: self.files[name] + b" "}
            with self.assertRaisesRegex(ValueError, "generated inputs"):
                verify.verify_inputs(bad)
        with self.assertRaisesRegex(ValueError, "regular file"):
            verify.classpath(self.data)
        verify.verify_kit()
        first, second = (revision.read(k) for k in (revision.FIRST, revision.MEASURED))
        self.assertEqual(sum(a != b for a, b in zip(first, second, strict=True)), 2)
        old, change = b"a\nb\n", b"@@ -1,2 +1,2 @@\n a\n-b\n+c\n"
        self.assertEqual(revision.apply_hunks(old, change), b"a\nc\n")
        for mutation in (
            change.replace(b"-b", b"-x"),
            change.replace(b"+1,2", b"+2,2"),
            change.replace(b"+1,2", b"+1,3"),
        ):
            with self.assertRaises(ValueError):
                revision.apply_hunks(old, mutation)

    def test_primary_closed_form(self):
        for name, row in self.refs.items():
            if row["cohort"] == "primary":
                result = arithmetic(name)
                self.assertEqual(len(result), int(row["rows"]))
                self.assertEqual(
                    truth.commitment(result, ("g", "a", "b")), (int(row["body_bytes"]), row["body_sha256"])
                )

    def test_physical_runs(self):
        graph = truth.Graph((self.data / "graph.nt").read_bytes())
        for name, query in self.queries.items():
            factors = diagnostics.factors(graph, truth.parse(query))
            row, d = self.refs[name], self.stats[name]
            for layout in (0, 1, 2):
                with self.subTest(name=name, layout=layout):
                    raw, _, expanded = packed(hit_words(*factors, layout), False)
                    combined, w, t = packed(hit_words(*factors, layout), True)
                    self.assertTrue(raw == combined, "weighted run or multiplicity changed")
                    self.assertEqual(
                        (expanded, w, t), tuple(int(d[k]) for k in ("rows", "weighted", "pushes"))
                    )
                    line, digest = marker_and_digest(raw)
                    self.assertEqual(digest, row["sha256"])
                    for arm in "FTS" + ("Z" if row["category"] != "admit" else ""):
                        self.assertIsNotNone(re.fullmatch(json.loads(row["markers_" + arm])[1], line))

    def test_crossings_preserve_projected_bags(self):
        for prefix, first in (("stride", 16068), ("fringe", 12106)):
            a, b = arithmetic(prefix + "ok"), arithmetic(prefix + "late")
            self.assertEqual(Counter(a), Counter(b))
            self.assertEqual(next(i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y), first)
            with self.assertRaisesRegex(ValueError, "ordered typed answer mismatch"):
                grade.compare(b"".join(truth.encoded(a, ("g", "a", "b"))), self.refs[prefix + "late"])

    def test_hidden_lane_cannot_be_ignored(self):
        cells = [[(0, 0, 0, 0), (0, 0, 2, 0)], [(0, 0, 1, 1)]]
        records, w, t = packed(cells, True)
        self.assertEqual((w, t), (1, 3))
        correct = [b for (_, _, _, b), copies in sorted(records) for _ in range(copies)]
        bad = [
            b
            for (_, _, _, b), copies in sorted((words[0], len(words)) for words in cells)
            for _ in range(copies)
        ]
        self.assertEqual(correct, [0, 1, 0])
        self.assertEqual(bad, [0, 0, 1])
        self.assertEqual(Counter(correct), Counter(bad))

    def test_guards_and_dispatch(self):
        for name, row in self.refs.items():
            expected = self.stats[name]
            self.assertEqual(row["markers_F"], row["markers_S"])
            self.assertEqual(json.loads(row["markers_F"])[1], json.loads(row["markers_T"])[1])
            x, z = (json.loads(row["markers_" + v]) for v in "XZ")
            direct = int(expected["inner"]) <= 128 and not int(expected["strict_crossings"])
            if direct:
                self.assertEqual(x[1].replace("observed", "guarded"), z[1])
                self.assertEqual(len(z), 2)
            else:
                self.assertEqual(x[1], "BRIDGE190 fallback")
                self.assertEqual(
                    z[2],
                    json.loads(row["markers_T"])[2].replace("GROUP253 weighted", "GROUP253 guarded-packed"),
                )
        self.assertEqual(int(self.stats["strideok"]["candidates"]), 1 << 19)
        self.assertEqual(int(self.stats["tightwide"]["candidates"]), (1 << 19) - 32)
        self.assertEqual(int(self.stats["singleok"]["inner"]), 127)
        self.assertEqual(int(self.stats["tightwide"]["inner"]), 129)

    def test_receipt_and_bad_bodies_in_memory(self):
        # A toy unit fixture exercises the completion format without launching Jena.
        columns = ("g", "a", "b")
        rows = [("urn:g", "urn:a", b) for b in ("urn:one", "urn:one", "urn:two")]
        raw = b"".join(truth.encoded(rows, columns))
        digest = grade.sha(raw)
        reference = dict(
            name="toy", rows=3, columns="g,a,b", sha256=digest, body_bytes=len(raw), body_sha256=digest
        )
        self.assertEqual(grade.compare(b"\n" + raw + b" ", reference), digest)
        for invalid in (
            raw.replace(b'"uri"', b'"literal"', 1),
            raw.replace(b'"g":{', b'"h":{', 1),
            raw.replace(b'"vars":', b'"vars":[],"vars":', 1),
            raw.replace(b'"g","a"', b'"a","g"', 1),
            b"".join(truth.encoded(rows[1:], columns)),
        ):
            with self.assertRaises(ValueError):
                grade.compare(invalid, reference)
        root = Path("in-memory")
        path = root / "answers" / "toy.json"
        summary = self.summary | {"cases": 1}
        table = f"name\tstatus\tbytes\tsha256\ntoy\tok\t{len(raw)}\t{digest}\n".encode("ascii")
        receipt = (
            f"ARQ 5.4.0\t{summary['graph_sha256']}\t{summary['requests_sha256']}\t1\t{grade.sha(table)}\n"
        ).encode("ascii")
        files = {path: raw, root / "status.tsv": table, root / "complete": receipt}
        with (
            patch.object(grade, "inputs", return_value=(summary, {}, [reference])),
            patch.object(Path, "iterdir", return_value=[path]),
            patch.object(grade, "read", side_effect=files.__getitem__),
        ):
            self.assertTrue(grade.grade(self.data, root, True)["ok"])
            for changed in files:
                saved = files[changed]
                files[changed] += b"x"
                self.assertFalse(grade.grade(self.data, root, True)["ok"])
                files[changed] = saved


if __name__ == "__main__":
    unittest.main(verbosity=2)
