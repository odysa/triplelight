#!/usr/bin/env python3
"""Independent graph-scan oracle, route counterexamples and strict grader tests."""
from bisect import bisect_left
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import suite

NS = "http://example.org/lane/"
XSD = "http://www.w3.org/2001/XMLSchema#"
SEAL = "ea186ff020fc2d22ebf8abf3ec9fd49aede50e4e0ce3e36d821cd800ed21da75"
PATH = ROOT / "fixture"


def iri(local):
    return {"type": "uri", "value": NS + local}


def lit(val, typ):
    return {"type": "literal", "value": str(val), "datatype": XSD + typ}


def names_of(query, variable):
    match = re.search(r"\?" + variable + r" IN \(([^()]*)\)", query)
    if not match:
        raise ValueError(query)
    constants = match[1].split(", ")
    if not all(re.fullmatch(r"x:[A-Za-z0-9]+", c) for c in constants):
        raise ValueError(constants)
    return [c[2:] for c in constants]


def read_graph():
    """The file grammar is deliberately smaller than general N-Triples."""
    node = r"<http://example\.org/lane/([A-Za-z0-9]+)>"
    line_pattern = re.compile(node + " " + node + " (?:" + node + '|(".*)) \\.\\n')
    kind, payload, small = defaultdict(list), defaultdict(list), []
    literals = {
        f'"{NS}A"', f'"7"^^<{XSD}integer>', '"A"@en', f'"true"^^<{XSD}boolean>',
    }
    with (PATH / "graph.nt").open(encoding="ascii", newline="") as stream:
        for line in stream:
            m = line_pattern.fullmatch(line)
            if m is None:
                raise ValueError(line)
            s, p, o, literal = m.groups()
            if p == "kind" and o:
                kind[o].append(s)
            elif p == "P" and o:
                payload[s].append(o)
            elif p == "small" and (o or literal in literals):
                small.append((s, o or literal))
            else:
                raise ValueError(line)
    return kind, payload, small


class Qualification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.summary = suite.fixture(PATH, False)
        cls.kind, cls.payload, cls.small = read_graph()

    def test_fixture(self):
        self.assertEqual(suite.file_sha(PATH / "SHA256SUMS"), SEAL)
        self.assertEqual(self.summary["graph"]["triples"], 99004)
        self.assertEqual(self.summary["cases"], 37)
        self.assertEqual((len(self.small), len(set(self.small))), (160, 160))
        self.assertEqual(sum(map(len, self.kind.values())), 65545)
        self.assertEqual(sum(len(set(rows)) for rows in self.kind.values()), 65545)
        self.assertEqual(sum(map(len, self.payload.values())), 33299)
        stream = [item for s in sorted(self.payload) for item in self.payload[s]]
        self.assertEqual(stream, [f"v{i:05d}" for i in range(33299)])
        self.assertEqual(set(self.kind), set("ABCDEZR") | {"noise"})
        self.assertEqual(set(self.kind["C"]), set(self.kind["R"]))
        self.assertEqual(set(self.kind["B"]) & set(self.payload), set())
        self.assertEqual(Counter(s for tags in self.kind.values() for s in tags),
                         Counter([f"s{i:05d}" for i in range(65544)] + ["s16382"]))
        self.assertTrue(all("missing" not in pair and "nowhere" not in pair for pair in self.small))
        for name, (query, expected, _) in self.cases.items():
            with self.subTest(case=name):
                self.assertTrue(query.startswith(f"PREFIX x: <{NS}> SELECT "))
                self.assertEqual(len(query.splitlines()), 1)
                self.assertLessEqual(len(suite.encoded(expected)), 9216)
                self.assertEqual(query.count("{"), query.count("}"))
                self.assertEqual(query.count("("), query.count(")"))
        self.assertEqual(self.cases["in_eight"][1], self.cases["in_nine"][1])
        self.assertEqual(self.cases["merge_8193"][1], self.cases["merge_nine"][1])

    def check_bindings(self, name, columns, bindings):
        expected = self.cases[name][1]
        self.assertEqual(expected["head"]["vars"], columns.split(), name)
        self.assertEqual(expected["results"]["bindings"], bindings, name)

    def test_small_graph_scan(self):
        counter = Counter()
        for name, (query, _, _) in self.cases.items():
            if not name.startswith("in_"):
                continue
            rows = []
            fields = "s t"
            if name == "in_graph":
                # No named graph in a single N-Triples document.
                pass
            elif name == "in_mixed":
                fields = "s"
                rows = [dict(s=iri(s)) for s, t in self.small
                        if t in {"A", f'"7"^^<{XSD}integer>', f'"{NS}A"'}]
            elif name == "in_subject":
                terms = {f'"7"^^<{XSD}integer>': lit(7, "integer"),
                         f'"true"^^<{XSD}boolean>': lit("true", "boolean"),
                         '"A"@en': {"type": "literal", "value": "A", "xml:lang": "en"}}
                rows = [dict(s=iri(s), t=terms[t]) for s, t in self.small
                        if s in names_of(query, "s")]
            elif name == "in_scratch":
                fields = "t"
                rows = [dict(t=iri(v)) for v in sorted(["nowhere", "nowhere", "A"])
                        if v in names_of(query, "t")]
            elif name == "in_not":
                rows = [dict(s=iri(s), t=iri(t)) for s, t in self.small
                        if s in {"q000", "q001", "q002", "q003"} and t not in {"A", "B", "missing"}]
            elif name == "in_bound_values":
                for s, t in self.small:
                    for left, right in [("q000", None), ("q000", "B"), ("q000", "B"),
                                        ("q001", "A"), ("q003", None)]:
                        if s == left and right in (None, t) and t in names_of(query, "t"):
                            rows.append(dict(s=iri(s), t=iri(t)))
            elif name in {"in_optional", "in_unbound"}:
                for left in ("missing", "q000", "q002"):
                    hits = [dict(s=iri(s), t=iri(t)) for s, t in self.small
                            if s == left and t in names_of(query, "t")]
                    rows.extend(hits or ([dict(s=iri(left))] if name == "in_optional" else []))
            elif name == "in_same_slot":
                fields = "s"
                rows = [dict(s=iri(s)) for s, t in self.small if t == s and s in names_of(query, "s")]
            elif name == "in_predicate":
                fields = "p t"
                rows = [dict(p=iri("small"), t=iri(t)) for s, t in self.small
                        if s == "q000" and t in names_of(query, "t")]
            else:
                allowed = names_of(query, "t")
                hits = [(s, t) for s, t in sorted(self.small) if t in allowed]
                if name == "in_extra_filter":
                    hits = [(s, t) for s, t in hits if s != "q000"]
                if name == "in_sum":
                    fields = "t n"
                    groups = Counter(t for _, t in hits)
                    rows = [dict(t=iri(t), n=lit(n, "integer")) for t, n in sorted(groups.items())]
                elif name == "in_project_bag":
                    fields = "s"
                    rows = [dict(s=iri(s)) for s, _ in hits]
                else:
                    if "LIMIT" in query:
                        limit, offset = re.search(r"LIMIT (\d+)(?: OFFSET (\d+))?", query).groups()
                        offset = int(offset or 0)
                        hits = hits[offset:offset + int(limit)]
                    rows = [dict(s=iri(s), t=iri(t)) for s, t in hits]
            self.check_bindings(name, fields, rows)
            counter["small"] += 1
        self.assertEqual(counter["small"], 22)


    def test_merge_graph_scan(self):
        def aggregate(pairs):
            return dict(matches=lit(len(pairs), "integer"),
                        subjects=lit(len({s for s, _ in pairs}), "integer"),
                        objects=lit(len({o for _, o in pairs}), "integer"))

        checked = 0
        for name, (query, _, desc) in self.cases.items():
            if not name.startswith("merge_"):
                continue
            tags = ["noise"] if "x:kind x:noise" in query else names_of(query, "t")
            self.assertEqual(tags, desc["join"]["choices"], name)
            driver = sorted((s, t) for t, ss in self.kind.items() if t in tags for s in ss)
            groups = defaultdict(list)
            for s, t in driver:
                for v in self.payload.get(s, []):
                    groups[t].append((s, v))
            pairs = sorted(pair for group in groups.values() for pair in group)
            self.assertEqual(len(driver), desc["join"]["seed_rows"])
            self.assertEqual(len({s for s, _ in driver}), desc["join"]["distinct_keys"])
            self.assertEqual(len(pairs), desc["join"]["matches"])
            if name in {"merge_duplicate", "merge_edges_dup"}:
                self.assertEqual(driver[8191:], [("s16382", "C"), ("s16382", "R")])
            if name in {"merge_8193", "merge_edges", "merge_slice"}:
                self.assertEqual(driver[8191:], [("s16382", "C"), ("s16384", "E")])
            if "GROUP BY" in query:
                rows = [dict(t=iri(t), **aggregate(group)) for t, group in sorted(groups.items())]
                self.check_bindings(name, "t matches subjects objects", rows)
            elif "COUNT(" in query:
                self.check_bindings(name, "matches subjects objects", [aggregate(pairs)])
            else:
                if "LIMIT" in query:
                    limit, offset = map(int, re.search(r"LIMIT (\d+) OFFSET (\d+)", query).groups())
                    pairs = pairs[offset:offset + limit]
                else:
                    probes = set(names_of(query, "v"))
                    self.assertEqual(len(probes), len(desc["probed_ranks"]))
                    self.assertTrue(probes - {v for _, v in pairs})
                    pairs = [(s, v) for s, v in pairs if v in probes]
                self.check_bindings(name, "s v", [dict(s=iri(s), v=iri(v)) for s, v in pairs])
            checked += 1
        self.assertEqual(checked, 15)

    def test_two_sided_rank_guards(self):
        # Logical numeric keys only. Storage may assign different TermId distances.
        scan = [int(s[1:]) for s in sorted(self.payload) for _ in self.payload[s]]
        for last_match, next_key, guess, lower in [(252, 256, 3, 1), (256, 260, 3, 10)]:
            next_position = bisect_left(scan, last_match + 1)
            xs = scan[next_position:]
            indexed = next_key - xs[0]
            true = bisect_left(xs, next_key)
            self.assertEqual((indexed, true), (guess, lower))
            left = xs[guess - 1] < next_key
            right = next_key <= xs[guess]
            self.assertEqual((left, right), (guess < lower, guess > lower))
            self.assertEqual(xs[true], next_key)
            self.assertIn(f"s{last_match:05d}", self.kind["A"])
            self.assertIn(f"s{next_key:05d}", self.kind["A"])
        self.assertGreater(len(self.payload["s16382"]), 4096)
        self.assertGreater(len(self.payload["s16384"]), 4096)
        self.assertGreater(len(self.payload["s04095"]), 8192)

    def test_mutations(self):
        cases = self.cases

        def comparison(name, change):
            original = cases[name][1]
            copy = deepcopy(original)
            change(copy["results"]["bindings"])
            return suite.compare(original, copy)["status"]

        self.assertEqual(comparison("in_eight", lambda bindings: bindings.reverse()), "wrong_order")
        self.assertEqual(comparison("in_project_bag", lambda bindings: bindings.pop(0)), "wrong_bag")
        self.assertEqual(comparison("merge_edges_dup", lambda bindings: bindings.pop()), "wrong_bag")
        self.assertEqual(comparison("in_optional", lambda b: b[0].update(t=iri("A"))), "wrong_bag")
        self.assertEqual(comparison("in_subject", lambda b: b[1]["t"].update({"xml:lang": "fr"})),
                         "wrong_bag")
        self.assertEqual(comparison("merge_8193", lambda b: b[0]["objects"].update(value="016897")),
                         "wrong_bag")
        self.assertEqual(comparison("merge_8193", lambda b: b[0]["matches"].update(datatype=XSD + "int")),
                         "wrong_bag")
        self.assertEqual(comparison("merge_4096", lambda b: b[0].update(matches=iri("4605"))),
                         "wrong_bag")
        with self.assertRaises(ValueError):
            comparison("in_optional", lambda b: b[0].update(t=None))

    def test_grader_preserves_every_case(self):
        cases = self.cases
        report = suite.grade(cases, PATH / "expected")
        self.assertEqual((report["exact"], report["failed"]), (37, 0))
        with TemporaryDirectory(dir=ROOT) as folder:
            results = Path(folder)
            malformed = {
                "in_one": b'{"head":{},"head":{}}',
                "in_empty": b'{"head":{"vars":["s","s"]},"results":{"bindings":[]}}',
                "in_graph": b'{"head":{"vars":["t","s"]},"results":{"bindings":[]}}',
                "in_optional": b'{"head":{"vars":["s","t"]},"results":{"bindings":[{"t":null}]}}',
                "in_scratch": b"{}{}",
                "merge_edges": b"\xff",
                "merge_broad": b" " * (suite.LIMIT + 1),
                "in_limit_zero": b'{"head":{"vars":["s"]},"results":{"bindings":[]}}',
                "surplus": b"{}",
            }
            for name, data in malformed.items():
                (results / f"{name}.json").write_bytes(data)
            report = suite.grade(cases, results)
            self.assertEqual(report["assigned"], 37)
            self.assertEqual(report["unassigned_json"], ["surplus.json"])
            self.assertEqual(Counter(v["status"] for v in report["cases"].values()),
                             Counter(exact=1, missing=29, invalid=6, wrong_header=1))
            self.assertEqual(report["cases"]["in_graph"]["status"], "exact")


if __name__ == "__main__":
    unittest.main(verbosity=2)
