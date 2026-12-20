"""Run with python3 -m unittest discover -s bench/vldb/generated_columns."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from measure import canonical, coverage_error, interleave
from reference import SCHEMA, TYPE, UB, WS, oracle, rank_order


def nt(subject, predicate, obj):
    return f"<urn:{subject}>\t<{predicate}>\t<urn:{obj}> .\n"


def expected(**groups):
    rows = [dict(k={"type": "uri", "value": f"urn:{key}"},
                 n={"type": "literal", "value": str(n),
                    "datatype": "http://www.w3.org/2001/XMLSchema#integer"})
            for key, n in groups.items()]
    return canonical(json.dumps({"head": {"vars": ["n", "k"]},
                                 "results": {"bindings": rows}}), ordered=False)


def run(dataset, lines, **options):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "in.nt"
        path.write_bytes("".join(lines).encode())
        out = oracle(dataset, path, Path(tmp) / "reference.sqlite", canonical, **options)
        assert out["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        return out


def answers(report):
    return {(q["phase"], q["label"], q["weighted"]): q["expected"] for q in report["queries"]}


class GeneratedTest(unittest.TestCase):
    def test_distinct_edges_and_inbound_peers_including_self(self):
        m, c, a, t = [UB + p for p in ("memberOf", "takesCourse", "advisor", "teacherOf")]
        lines = [nt("s1", m, "A"), nt("s1", m, "B"), nt("s2", m, "A"), nt("s4", m, "B"),
                 nt("s1", c, "1"), nt("s1", c, "2"), nt("s2", c, "1"), nt("s3", c, "1"),
                 nt("1", TYPE, "course"), nt("2", TYPE, "graduate"),
                 nt("s1", a, "F"), nt("s2", a, "G"), nt("F", TYPE, "full"), nt("G", TYPE, "assoc"),
                 nt("F", t, "1"), nt("F", t, "2"), nt("s1", m, "A"), nt("s3", c, "1"),
                 '<urn:s1> <urn:name> "a literal with spaces" .\n']
        report = run("lubm", lines)
        self.assertEqual(report["domains"][m]["edges"], 4)
        self.assertEqual(report["domains"][m]["physical"], 5)
        info = report["phases"]["enrollment"]
        self.assertEqual((info["group_only"], info["link_only"], info["paired_rows"]), (1, 1, 5))
        got = answers(report)
        self.assertEqual(got["enrollment", "urn:course", False], expected(A=2, B=1))
        self.assertEqual(got["enrollment", "urn:course", True], expected(A=6, B=3))
        self.assertEqual(got["advising", "urn:full", True], expected(A=2, B=2))
        self.assertEqual(got["advising", "urn:assoc", True], expected())
        self.assertIn(f"?w <{c}> ?t", report["queries"][1]["query"])
        self.assertEqual(report["queries"], run("lubm", reversed(lines))["queries"])

    def test_watdiv_skew_and_optional_missing_witnesses(self):
        region, offer = SCHEMA + "eligibleRegion", "http://purl.org/goodrelations/includes"
        nationality, likes = SCHEMA + "nationality", WS + "likes"
        genre, tag = WS + "hasGenre", "http://ogp.me/ns#tag"
        lines = [nt("u", nationality, "A"), nt("v", nationality, "B"),
                 nt("u", likes, "p"), nt("u", likes, "q"), nt("v", likes, "p"),
                 nt("a", region, "A"), nt("a", region, "B"), nt("b", region, "A"),
                 nt("a", offer, "p"), nt("a", offer, "q"), nt("b", offer, "p"),
                 nt("p", TYPE, "book"), nt("q", TYPE, "movie"),
                 nt("p", genre, "x"), nt("p", genre, "y"), nt("q", genre, "x"),
                 nt("p", tag, "food"), nt("p", tag, "food"), nt("p", tag, "travel")]
        data = run("watdiv", lines)
        rare = run("watdiv", lines, selective_first=True)
        self.assertEqual(answers(data), answers(rare))
        self.assertEqual(data["queries"][0]["label"], "urn:book")
        self.assertEqual(rare["queries"][0]["label"], "urn:movie")
        self.assertEqual(len({q["query"] for q in data["queries"]}), 8)
        got = answers(data)
        self.assertEqual(got["likes", "urn:book", True], expected(A=2, B=2))
        self.assertEqual(got["offers", "urn:x", False], expected(A=3, B=2))
        self.assertEqual(got["offers", "urn:x", True], expected(A=4, B=2))

    def test_reject_unknown_lexical_forms(self):
        for line in ['<urn:s> <{0}> "course" .', '_:s <{0}> <urn:o> .',
                     r'<urn:s> <{0}> <urn:\u006F> .', r'<urn:s> <urn:\u0061> <urn:o> .',
                     '<urn:s> <{0}> <urn:o> <urn:g> .']:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "line 1"):
                run("lubm", [line.format(TYPE)])
        with self.assertRaisesRegex(ValueError, "missing required predicate"):
            run("watdiv", [nt("u", WS + "likes", "p")])

    def test_interleaving_keeps_a_fixed_request_budget(self):
        queries = [dict(phase=p, step=i, query=f"{p}{i}") for p in ("left", "right") for i in (1, 2)]
        for ratio, expected in [(1, 42), (20, 80)]:
            schedule = list(interleave(queries, ratio))
            self.assertEqual(len(schedule), 100)
            self.assertTrue(all(q["phase"] == "left" and q["stage"] == "prime" for q in schedule[:16]))
            self.assertTrue(all(q["stage"] == "mix" for q in schedule[16:]))
            self.assertEqual(schedule[16 + ratio]["phase"], "left")
            new = [q for q in schedule if q["phase"] == "right"]
            self.assertEqual([q["step"] for q in new], list(range(1, expected + 1)))
            self.assertEqual([q["query"] for q in new[:3]], ["right1", "right2", "right1"])
        self.assertNotIn("stage", queries[0])

    def test_anchors_and_traces(self):
        self.assertEqual(list(rank_order(10, 4, False)), [0, 9, 3, 6])
        self.assertEqual(list(rank_order(2, 4, True)), [1, 0])
        self.assertEqual(list(rank_order(1, 4, True)), [0])
        cold = dict(strategies=["factorized-tree"],
                    cache=[dict(status="seen", predicate=1), dict(status="rejected", predicate=2)])
        hot = dict(strategies=["factorized-tree"],
                   cache=[dict(status="ready", predicate=1), dict(status="hit", predicate=2)])
        self.assertIsNone(coverage_error([cold, hot], "pair"))
        self.assertIsNone(coverage_error([cold], "control"))
        self.assertIsNotNone(coverage_error([cold], "pair"))
        self.assertIsNotNone(coverage_error([hot], "control"))
        self.assertIsNotNone(coverage_error([dict(cold, cache=[])], "control"))
        self.assertIsNotNone(coverage_error([dict(hot, strategies=["other"])], "pair"))
