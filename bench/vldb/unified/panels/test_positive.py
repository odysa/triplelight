"""Direct set and witness comparisons, including the two registered packets."""

from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest

from .positive import build, encode, run


ROOT = Path(__file__).parent
MAX = (1 << 64) - 1
ORDERS = tuple(permutations(range(3)))
PINS = {
    "compact": ("b4f5f693804b7ea975b1fefb3eafe71a743902e16e26caa6ee7f59793b552b74", 59, 59, 2, 4),
    "expanded": ("4bb057ed65bf8dbac65c098955728593436588500957bb163bddf02b35eeb181", 65, 64, 3, 5),
}


def direct(edges, question):
    """Set comprehensions on small fixtures, independent of SQLite and SPO passes."""
    (op, args), = question.items()
    if op.startswith("intersect"):
        def get(key):
            index, a, b = key
            x, y, z = ORDERS[index]
            return {row[z] for row in edges if row[x] == a and row[y] == b}
        product = [(v,) for v in sorted(get(args[0]) & get(args[1]))]
    else:
        s, (p, q, r) = args
        product = sorted((x, y) for x, label, y in edges
                         if label == q and (s, p, x) in edges and (s, r, y) in edges)
    value = None
    if op in ("intersect_count", "aggregate"):
        value = str(len(product))
        product = [(len(product), 0)]
    data = b"".join(pack("<" + "Q" * len(row), *row) for row in product)
    fold = 0
    for row in product:
        for v in row:
            fold = ((fold * 128 & MAX) + (fold >> 57) + v) & MAX
    return dict(rows=len(product), sha256=sha256(data).hexdigest(), scalar=value, fold=fold)


def write(path, rows):
    raw = b"".join(pack("<QQQ", *t) for t in rows)
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


class Positive(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.input = self.base / "rows.bin"

    def test_unsigned_boundaries_duplicates_and_projection_multiplicity(self):
        # Two proper witnesses give the same y. All three families share keys.
        e = {(0, MAX, 1), (0, MAX, 2), (0, 7, MAX), (0, 8, MAX),
             (1, 1 << 63, MAX), (2, 1 << 63, MAX), (MAX, MAX, 0)}
        digest = write(self.input, sorted([*e, (0, MAX, 1)]))
        packet = build(self.input, digest)
        meta = json.loads(packet["manifest.json"])
        self.assertEqual((meta["distinct"], meta["duplicates"]), (7, 1))
        self.assertGreater(meta["discovery"]["triangle"]["repeated"], 0)
        queries, answers = (json.loads(packet[k]) for k in ("queries.json", "expected.json"))
        self.assertEqual({a["cohort"] for a in answers},
                         {"positive-" + r for r in ("forward", "reverse", "predicates", "triangle")})
        for i, (q, answer) in enumerate(zip(queries, answers, strict=True)):
            expected = direct(e, q)
            self.assertEqual(answer["slot"], i)
            self.assertEqual({k: answer[k] for k in expected}, expected)

    def test_prefix_can_select_but_cannot_truncate_an_answer(self):
        e = [(0, 1, 2), (0, 1, 3), (0, 2, 2), (0, 2, 3)]
        packet = build(self.input, write(self.input, e), limit=3)
        meta = json.loads(packet["manifest.json"])
        self.assertFalse(meta["full_discovery"])
        self.assertEqual(meta["cases"][0]["discovery"]["matches"], 1)
        self.assertEqual(meta["cases"][0]["actual"]["matches"], 2)
        self.assertEqual(json.loads(packet["expected.json"])[1]["scalar"], "2")

    def test_exact_source_and_verification(self):
        digest = write(self.input, [(1, 2, 3), (1, 4, 3)])
        out = self.base / "packet"
        with self.assertRaisesRegex(ValueError, "need native"):
            build(self.input)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            build(self.input, "0" * 64)
        (self.base / "native.json").write_bytes(encode(dict(dump_sha256=digest)))
        with self.assertRaisesRegex(ValueError, "disagree"):
            build(self.input, "0" * 64)
        self.assertEqual(run(self.input, out), run(self.input, out, check=True))
        with self.assertRaises(FileExistsError):
            run(self.input, out)
        (out / "expected.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "changed expected"):
            run(self.input, out, check=True)

    def test_reject_bad_stream_and_absent_witnesses(self):
        for edges, error in (([], "empty"), ([(0, 1, 2)], "no positive"),
                             ([(1, 2, 3), (0, 2, 3)], "order")):
            with self.assertRaisesRegex(ValueError, error):
                build(self.input, write(self.input, edges))
        self.input.write_bytes(b"x" * 23)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            build(self.input, "0" * 64)

    def test_registration(self):
        for variant, (digest, total, proper, repeats, medium) in PINS.items():
            root = ROOT / "yago" / variant
            raw = (root / "manifest.json").read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), digest)
            manifest = json.loads(raw)
            for key, value in manifest["files"].items():
                self.assertEqual(sha256((root / key).read_bytes()).hexdigest(), value)
            self.assertTrue(manifest["full_discovery"])
            cases = manifest["cases"]
            queries = json.loads((root / "queries.json").read_bytes())
            expected = json.loads((root / "expected.json").read_bytes())
            self.assertEqual(len({c["query_sha256"] for c in cases}), 106)
            for i, (q, case, row) in enumerate(zip(queries, cases, expected, strict=True)):
                self.assertEqual((i, i), (case["slot"], row["slot"]))
                self.assertEqual(case["query_sha256"], sha256(encode(q)).hexdigest())
                self.assertEqual(case["answer_sha256"], row["sha256"])
                self.assertEqual(case["discovery"], case["actual"])
                if i % 2:
                    self.assertEqual(row["scalar"], str(expected[i - 1]["rows"]))
                    self.assertEqual(row["rows"], 1)
                else:
                    self.assertEqual(row["rows"], case["actual"]["matches"])
                    self.assertGreater(row["rows"], 0)
            pairs = [c["actual"] for c in cases[:72:2]]
            joins = [c["actual"] for c in cases[72::2]]
            self.assertEqual((len(pairs), len(joins)), (36, 17))
            self.assertEqual(sum(8 <= p["shorter"] < 64 for p in pairs), medium)
            self.assertEqual(sum(p["longer"] >= 64 for p in pairs), 7)
            self.assertTrue(all(j["proper"] for j in joins))
            self.assertEqual(sum(j["matches"] for j in joins), total)
            self.assertEqual(sum(j["proper"] for j in joins), proper)
            self.assertEqual(sum(j["matches"] - j["endpoints"] for j in joins), repeats)
            self.assertEqual(sum(j["matches"] > j["endpoints"] for j in joins), 2)
