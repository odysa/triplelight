"""Tiny algebra checks and mocked CLI receipts. No external binary required."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import seed_capture as cap
import seed_check as check
from seed_probes import LIMIT, MAX, graph, literal, probes


def wire(case, rows):
    return cap.encode(dict(head=dict(vars=case.columns), results=dict(bindings=rows)))


class Expectations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = probes()

    def test_inventory_and_seed_identity(self):
        self.assertEqual(len(graph().splitlines()), 11)
        self.assertEqual(len(self.cases), 90)
        self.assertEqual(len({p.query for p in self.cases.values()}), 90)
        tags = self.cases["i-tags-bag"].rows
        self.assertEqual(len(tags), 45)
        self.assertEqual(sum(r["z"] == literal(1) for r in tags), 30)
        self.assertEqual(len(check.bag(tags)), 30)
        self.assertEqual(len(self.cases["d-widths-bag"].rows), 33)
        self.assertEqual(len(self.cases["d-misses-bag"].rows), 15)

    def test_prebound_hit_and_irregular_witness(self):
        for key, expected in (("hit", (20, 10, 2)), ("middle", (35, 15, 3)),
                              ("absent", (15, 5, 1)), ("irregular", (24, 8, 0)), ("short", (28, 8, 2))):
            for family in "id":
                row = self.cases[f"{family}-{key}-pairs"].rows[0]
                self.assertEqual(tuple(row[k] for k in ("n", "hits", "pairs")), tuple(map(literal, expected)))
        rows = self.cases["d-alias-bag"].rows
        self.assertTrue(all(r["x"] == r["y"] == r["v"] for r in rows))

    def test_unbound_and_reset_are_material(self):
        integer = self.cases["i-twice-fold"]
        self.assertEqual(integer.rows, [dict(d=literal(MAX), n=literal(30))])
        zero = [dict(integer.rows[0], s=literal(0))]
        self.assertEqual(check.classify("", integer, zero, None, False), "different")
        double = self.cases["d-twice-fold"]
        wrong = [dict(double.rows[0], s=literal(50, "double"))]
        self.assertEqual(check.classify("", double, wrong, None, False), "different")
        self.assertEqual(double.rows[0]["s"], literal(25, "double"))

    def test_slice_requires_real_subbag_and_no_overcredit(self):
        p = self.cases["i-twice-unordered"]
        for chosen in (p.rows[:LIMIT], p.rows[-LIMIT:]):
            self.assertEqual(check.classify("", p, chosen, None, False), "inconclusive")
        for bad in (p.rows[:LIMIT-1], [p.rows[0]] * LIMIT):
            self.assertEqual(check.classify("", p, bad, None, False), "different")
        ordered = self.cases["i-twice-ordered"]
        self.assertEqual([row["v"] for row in ordered.rows], [literal(MAX)] * LIMIT)

    def test_invalid_terms_and_missing_control(self):
        p = self.cases["d-hit-fold"]
        rows = [dict(n=literal(20), s=literal(0, "double"), d=literal(0, "double"))]
        self.assertEqual(check.classify("d-hit-fold", p, rows, None, False), "incomplete")
        self.assertEqual(check.classify("d-hit-fold", p, rows, rows, False), "same")
        for value in ("NaN", "1e4000", "broken"):
            invalid = [dict(rows[0], d=literal(value, "double"))]
            with self.assertRaises(ValueError):
                check.answer(wire(p, invalid), p)
        with self.assertRaises(ValueError):
            check.parse(b'{"bindings":[],"bindings":[]}')

    def test_pair_comparison_preserves_all_categories(self):
        keys = ("i-one-bag", "d-twice-bag", "d-twice-unordered", "i-absent-fold")
        subset = {k: self.cases[k] for k in keys}
        left = {k: p.rows for k, p in subset.items()}
        right = {k: list(reversed(v)) for k, v in left.items()}
        left[keys[2]], right[keys[2]] = left[keys[2]][:LIMIT], right[keys[2]][:LIMIT]
        right[keys[1]].pop()
        right[keys[3]] = None
        self.assertEqual(check.compare(subset, left, right),
                         dict(same=1, different=[keys[1]], inconclusive=[keys[2]], incomplete=[keys[3]]))

    def test_capture_and_extension(self):
        subset = {k: self.cases[k] for k in ("d-twice-bag", "i-hit-fold", "i-twice-unordered")}
        by_query = {p.query.decode(): p for p in subset.values()}

        def run(cmd, env, **kwargs):
            if cmd[1] == "build-disk":
                directory = cmd[3]
                directory.mkdir()
                inline = env["TL_VALUE_IDS"] == "source"
                for key in ("spo", "pos", "pso", "osp", "dictionary.unified", "MANIFEST"):
                    (directory / key).write_bytes(b"RDFIDX07" if inline else b"RDFIDX05")
                if inline:
                    (directory / "values").write_bytes(b"x")
            elif cmd[1] == "query":
                case = by_query[cmd[3]]
                rows = case.rows[:LIMIT] if case.kind == "unordered" else case.rows
                if cmd[0].name == "later" and case.kind == "bag":
                    raise subprocess.TimeoutExpired(cmd, 8, output=b"prefix")
                return subprocess.CompletedProcess(cmd, 0, wire(case, rows))

        with TemporaryDirectory() as tmp, patch("seed_capture.subprocess.run", side_effect=run):
            parent = Path(tmp)
            first, second = parent / "first", parent / "second"
            for binary in ("early", "later"):
                (parent / binary).write_text(binary)
            cap.capture(first, [("V8", parent / "early", "1" * 40)], subset)
            report = check.replay(first, subset)
            raw = cap.encode(report)
            (first / "report.json").write_bytes(raw)
            pin = cap.digest(raw)
            self.assertEqual(check.check(first, pin, subset), report)
            self.assertNotIn(str(parent), raw.decode())
            args = ["seed_check.py", str(second), "--extend", str(first), pin,
                    "--arm", "V9a", str(parent / "later"), "2" * 40]
            with patch("sys.argv", args), patch("seed_check.probes", return_value=subset), redirect_stdout(StringIO()):
                self.assertEqual(check.main(), 1)
            new = check.replay(second, subset)
            self.assertEqual(new["runs"]["V8/source"], report["runs"]["V8/source"])
            self.assertEqual(new["runs"]["V9a/source"]["counts"]["incomplete"], 1)
            self.assertEqual((second / "runs/V9a/source/d-twice-bag.json").read_bytes(), b"prefix")
            for filename in ("runs/V8/source/image/values", "runs/V8/legacy/i-hit-fold.json",
                             "inputs/source.nt", "inputs/d-twice-bag.rq", "report.json"):
                path = first / filename
                before = path.read_bytes()
                path.write_bytes(before + b" ")
                with self.assertRaises(ValueError):
                    check.check(first, pin, subset)
                path.write_bytes(before)
