"""Public synthetic and mutation tests. No graph, service, compilation or network access."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import answers as a
import capture
import history
import model
import protocol as p
import verify


def unary(*names):
    cells = [{"v": {"type": "uri", "value": "urn:toy:" + name}} for name in names]
    return a.packed({"head": {"vars": ["v"]}, "results": {"bindings": cells}})


REPORT = (b"H 3 5 1 2 1 1\nA 2 2 3 1 1\n2\nA 4 1 3 1 1\n3\nA 8 1 3 0 0\n"
          b"A 3 3 2 1 2\n1\n2\nEND\n")


class SyntheticSection:
    count = 3

    def lookup(self, ids):
        return [f"urn:toy:{i}".encode() for i in ids]


class OracleTests(unittest.TestCase):
    def test_cycles(self):
        self.assertEqual(model.project(set(), []), 0)
        self.assertEqual(model.project({0, 1}, [(0, 1)]), 0)
        self.assertEqual(model.project({0, 1}, [(0, 1), (1, 0), (0, 1)]), 3)
        self.assertEqual(model.project({0, 1}, [(0, 0), (0, 0), (1, 0)]), 1)
        self.assertEqual(model.project({0, 1}, [(1, 1), (2, 2)]), 2)
        self.assertEqual(model.exhaustive(), 19494)

    def test_bad_blocks(self):
        self.assertRaises(ValueError, model.certificate, {0, 1}, {(0, 1)}, {0: 0, 1: 0})
        self.assertRaises(ValueError, model.certificate, {0, 1}, {(0, 1), (1, 0)}, {0: 0, 1: 1})

    def test_terms(self):
        raw = unary("a", "b")
        self.assertEqual(a.bag(raw), a.bag(unary("b", "a")))
        self.assertNotEqual(a.typed(a.bag(raw)), a.typed(a.bag(unary("c", "a"))))
        self.assertNotEqual(a.typed(a.bag(raw)), a.typed(a.bag(raw.replace(b'"v"', b'"z"'))))
        for bad in (unary("a", "a"), raw.replace(b'"uri"', b'"bnode"'), raw.replace(b'"uri"', b'"literal"'),
                    raw.replace(b'"type":', b'"type":"uri","type":'), raw.replace(b'"v":', b'"other":'),
                    raw.replace(b'"value":', b'"datatype":"u","value":'), raw[:-2]):
            self.assertRaises(ValueError, a.bag, bad)

    def test_commitment(self):
        values = {k: a.bag(unary(*(f"{k}{v}" for v in range(n)))) for k, n in a.ROWS.items()}
        original = a.commitment(values)
        self.assertEqual(a.commitment(dict(reversed(values.items()))), original)
        self.assertRaises(ValueError, a.commitment, values | {"D": values["A"]})
        values["A"] = a.bag(unary(*(str(i) for i in range(a.ROWS["A"]))))
        self.assertNotEqual(a.commitment(values), original)

    @unittest.skipIf(sys.platform == "win32", "historical collector imports POSIX modules")
    def test_archived_parser(self):
        sys.path.insert(0, str(a.HERE / "oracle"))
        import collect

        plan = dict(variable="v", graph={"expected_triples": 5}, registered_edges=[1, 2],
                    controls=[a.typed(a.bag(raw)) for raw in (unary("2"), unary("3"), unary())])
        got = {}

        def save(index, raw):
            got[index] = a.bag(raw)
            return a.digest(raw)

        report = collect.interpret(REPORT, SyntheticSection(), plan, save)
        self.assertEqual(got[3], a.bag(unary("1", "2")))
        a.transcript(REPORT, report)
        for bad in (REPORT.replace(b"A 3", b"A 4"), REPORT.replace(b"1\n2\nEND", b"2\n2\nEND"),
                    REPORT.replace(b"1\n2\nEND", b"1\n3\nEND"), REPORT + b"END\n", REPORT[:-4]):
            self.assertRaises(ValueError, a.transcript, bad, report)
            self.assertRaises((ValueError, StopIteration), collect.interpret, bad, SyntheticSection(), plan, save)
        plan["controls"][0] = plan["controls"][1]
        self.assertRaises(ValueError, collect.interpret, REPORT, SyntheticSection(), plan, save)


class TrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = a.parse(a.pinned(a.HERE / "evidence.json", verify.EVIDENCE))

    def test_scope(self):
        base, patch = history.manifests(self.data)
        self.assertEqual((len(base), len(patch)), (632, 634))
        bad = deepcopy(self.data)
        bad["inputs"]["changes"]["Cargo.toml"] = "0" * 64
        self.assertRaises(ValueError, history.manifests, bad)
        self.assertRaises(ValueError, history.table, [("../outside", "a" * 64)])
        self.assertRaises(ValueError, history.table, [("a", "a"*64), ("./a", "b"*64)])

    def test_patch(self):
        hunk = [b"@@ -2,2 +2,3 @@\n", b" b\n", b"-c\n", b"+x\n", b"+y\n"]
        self.assertEqual(history.apply(b"a\nb\nc\n", list(hunk)), b"a\nb\nx\ny\n")
        self.assertRaises(ValueError, history.apply, b"a\nb\nd\n", list(hunk))
        self.assertRaises(ValueError, history.apply, b"a\nb\nc\n", list(hunk[:-1]))

    def test_receipts(self):
        self.assertEqual(len(p.protocol(self.data)), 162)
        mutations = [
            ("compiled", "builds", "patch", "http", "0" * 64),
            ("trial", "policy", "U", "compact"),
            ("trial", "limits", "swap", 1),
            ("phases", "diagnostic", "target_trace", {"accepted": 3}),
            ("phases", "timed", "audit_exit", 0),
            ("phases", "timed", "outcomes", {"match": 256}),
        ]
        for *path, key, value in mutations:
            bad = deepcopy(self.data)
            node = bad
            for token in path:
                node = node[token]
            node[key] = value
            self.assertRaises(ValueError, p.protocol, bad)
        commands = (a.HERE / "commands.tsv").read_bytes()
        self.assertRaises(ValueError, p.command_table, commands.replace(b"pilot\t1\t", b"pilot\t2\t"))

    def test_schedule(self):
        rows = [p.CALLS]
        for phase in p.PHASES:
            for job in p.schedule(phase):
                for row in p.expected(job):
                    size = "-" if row[7] != "match" else 64
                    rows.append("\t".join(map(str, [*row[:9], size, row[-1], 99, 100])) + "\n")
        data = "".join(rows).encode()
        p.validate_calls(data)
        for bad in (data + rows[-1].encode(), data.replace(b"memory_limit", b"match", 1),
                    data.replace(b"\t503\t", b"\t-\t", 1), data.replace(b"\t235\t", b"\t234\t", 1),
                    data.replace(b"repeat", b"cold", 1), data.replace(b"\t99\t", b"\t101\t", 1)):
            self.assertRaises(ValueError, p.validate_calls, bad)

    def test_markers(self):
        row = next(p.expected(next(p.schedule("pilot"))))
        event = dict(mode="compact", status="accepted", arms=2, candidates=300, scc_bytes=6000,
                     count_seeks=7, fill_seeks=7, edge_seeks=10, order_seeks=9, rows=235)
        line = ("DIAGONAL342 " + " ".join(f"{k}={v}" for k, v in event.items()) + "\n").encode()
        capture.trace(line, event, row)
        self.assertRaises(ValueError, capture.trace, line+line, event, row)
        self.assertRaises(ValueError, capture.trace, line, event, ("timed", *row[1:]))
        self.assertRaises(ValueError, capture.trace, line.replace(b"6000", b"6001"), event | {"scc_bytes": 6001}, row)


if __name__ == "__main__":
    unittest.main()
