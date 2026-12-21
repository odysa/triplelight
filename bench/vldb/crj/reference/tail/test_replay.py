"""Exercise every three-vertex relation with no benchmark input or production dependencies."""

from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import copy
import hashlib
import re
import struct
import subprocess
import unittest

from compile_paths import program
from decode import outputs, term, typed
from project import HERE, PREFIX
from replay import audit, check_answers, receipt
from prepare import Case


def query(number, body):
    text = re.sub(r"[PQ]\d+", lambda m: "<" + PREFIX[m[0][0]] + m[0] + ">", body)
    return Case("g", number, ("SELECT * WHERE { " + text + " }").encode())


def expected(mask):
    nodes = (1, 2, 3)
    rel = {(s, t) for i, (s, t) in enumerate(product(nodes, repeat=2)) if mask >> i & 1}
    reach = set(rel)
    for k in nodes:
        reach.update(
            {
                (a, b)
                for a, b in product(nodes, repeat=2)
                if (a, k) in reach and (k, b) in reach
            }
        )
    p = f"P{mask}"
    adjacent = [s for s in nodes if (s, 1) in rel]
    yield f"?x1 ({p})+ ?x1", [(s,) for s in nodes if (s, s) in reach]
    yield f"?x1 ({p})* Q1", [(s,) for s in nodes if s == 1 or (s, 1) in reach]
    yield f"Q1 ^({p})? ?x1", [(s,) for s in sorted({1, *adjacent})]
    yield (
        f"?x1 (({p}/{p})/{p}) ?x1",
        [
            (s,)
            for s, a, b in product(nodes, repeat=3)
            if (s, a) in rel and (a, b) in rel and (b, s) in rel
        ],
    )
    yield f"?x1 ({p}|{p}) Q1", [(s,) for s in adjacent] * 2
    yield f"?x1 (({p}|{p}))+ Q1", [(s,) for s in nodes if (s, 1) in reach]
    yield f"?x1 {p} Q1 . ?x1 {p} Q1 .", [(s,) for s in adjacent]
    yield (
        f"?x1 {p} Q1 . OPTIONAL {{ ?x1 {p} ?x2 . }}",
        [(s, t) for s, t in rel if s in adjacent],
    )
    yield (
        f"?x1 {p} Q1 . OPTIONAL {{ ?x2 {p} ?x2 . }}",
        [
            (s, t)
            for s in adjacent
            for t in ([v for v in nodes if (v, v) in rel] or [0])
        ],
    )
    yield (
        f"?x1 {p} ?x2 . ?x2 ({p})* ?x1 .",
        [(s, t) for s, t in rel if s == t or (t, s) in reach],
    )
    yield f"Q4 ({p})* ?x1", [(4,)]
    yield f"?x1 ({p}/({p})*) Q1", [(s,) for s, t in rel if t == 1 or (t, 1) in reach]


class Replay(unittest.TestCase):
    def test_graphs(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "catalog.txt").write_text("Q1 1\nQ4 4\n")
            cases = []
            refs = {}
            for mask in range(512):
                with (d / f"P{mask}.pairs").open("wb") as out:
                    for pos in range(9):
                        if mask >> pos & 1:
                            s, t = divmod(pos, 3)
                            out.write(struct.pack("<II", t + 1, s + 1))
                for body, answers in expected(mask):
                    c = query(len(cases), body)
                    cases.append(c)
                    refs[c.key] = Counter(answers)
            plan = d / "plan"
            plan.write_text("\n".join(program(d, cases)) + "\n")
            binary = d / "solve"
            subprocess.run(
                [
                    "rustc",
                    "--edition",
                    "2024",
                    "-Dwarnings",
                    HERE / "solve.rs",
                    "-o",
                    binary,
                ],
                check=True,
            )
            log = d / "out"
            with log.open("x") as fp:
                subprocess.run(
                    [binary, d, plan, d / "rows"],
                    check=True,
                    stdout=fp,
                    stderr=subprocess.PIPE,
                )
            results = outputs([(log, d / "rows")])
            self.assertEqual(results.keys(), refs.keys())
            for k, (file, width) in results.items():
                values = struct.iter_unpack("<" + "I" * width, file.read_bytes())
                self.assertEqual(Counter(values), refs[k], k)

    def test_scope(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "catalog.txt").write_text("Q1 1\nQ170539 2\n")
            for body in (
                "?x1 (P1/P1)* Q1",
                "?x1 ?x2 ?x3",
                "?x1 P1 Q1 FILTER(false)",
                "?x1 ?x2 Q170539 . ?x2 P1 Q1",
                "?x1 P1 Q1 . ORDER BY ?x1",
            ):
                with self.assertRaises((IndexError, ValueError)):
                    list(program(d, [query(0, body)]))
            self.assertIn(
                "edge 0 1 = any", list(program(d, [query(0, "?x1 ?x2 Q170539")]))
            )

    def test_receipts(self):
        self.assertEqual(len(audit()), 138)
        info = receipt("registration")
        for key in ("held_controls", "extra_targets", "keys"):
            edited = copy.deepcopy(info)
            edited[key].pop()
            with self.assertRaises(ValueError):
                check_answers(receipt("answers"), edited)
        answers = receipt("answers")
        answers[info["held_controls"][0]][1] = "0" * 64
        with self.assertRaises(ValueError):
            check_answers(answers, info)

    def test_bag(self):
        self.assertEqual(term(["U", "dXJuOmE="]), dict(type="uri", value="urn:a"))
        self.assertEqual(
            term(["L", "YQ==", "ZW4=", ""]),
            {"type": "literal", "value": "a", "xml:lang": "en"},
        )
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "rows"
            f.write_bytes(struct.pack("<IIII", 1, 0, 1, 0))
            terms = {0: b"null", 1: b'{"type":"uri","value":"urn:a"}'}
            expected = hashlib.sha256(
                b'["x1", "x2"]' + 2 * b'\n[{"type":"uri","value":"urn:a"},null]'
            ).hexdigest()
            self.assertEqual(typed(["x1", "x2"], f, terms, set()), [2, expected])
            f.write_bytes(struct.pack("<II", 2, 3))
            with self.assertRaises(ValueError):
                typed(["x1", "x2"], f, terms, {2, 3})
