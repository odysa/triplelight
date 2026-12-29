"""Public mutations on invented terms and graphs, with no HDT or Java dependencies."""

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import replay
from report import SHARED, check, eligibility, encode, parse, sha


def answer(values):
    rows = [{"v": {"type": "uri", "value": v}} for v in values]
    return encode(dict(head={"vars": ["v"]}, results={"bindings": rows}))


def fixture():
    triples = [(1, 0, 2), (1, 1, 2), (2, 1, 1)]
    payload = "".join(f"<urn:n{x}> <urn:p{p}> <urn:n{y}> .\n" for x, p, y in triples).encode()
    transcript = (f"B 3 3 0 0 {SHARED-2} 2 3\n" +
                  "".join(f"E {x} {p} {y}\n" for x, p, y in triples) + "F 3\n").encode()
    boundary = dict(mask=3, active=3, source_only=0, sink_only=0, isolated=SHARED-2,
                    residual_nodes=2, residual_triples=3, graph=sha(payload), nt_bytes=len(payload),
                    term_bytes=len(b"urn:n1urn:n2"))
    return transcript, payload, boundary


def graph(transcript, payload, boundary):
    labels = [sha(f"urn:p{i}".encode()) for i in range(4)]
    return replay.graph(BytesIO(transcript), payload, 3, [1, 2, 0, 0], labels, [1, 2, 3, 4], {}, boundary)


class ToyLedger:
    def __init__(self):
        self.answer = answer(["urn:n1", "urn:n2"])
        self.query = b"synthetic request"
        self.boundary = fixture()[2]
        g = self.boundary["graph"]
        log = ("engine\t5.4.0\t21\t1\ttrue\n" + f"graph\t{g}\t3\t0\n" +
               f"query\tcase\t{sha(self.query)}\tok\t{sha(self.answer)}\t{len(self.answer)}\t-\n"
               "end\t0\n").encode()
        self.receipt = {"inputs": {"launch_adjusted": sha(b"toy")}}
        event = dict(mask=3, query=sha(self.query), body=sha(self.answer), expected="frozen",
                     typed=replay.typed(replay.body(self.answer)), ledger=sha(log), stderr=sha(b""))
        self.files = {"arq.out": log, "arq.err": b"", "match.json": encode(event),
                      "arq.exit": encode(dict(exit=0, peak_darwin_bytes=1200, timeout=False)),
                      "input/queries/case.rq": self.query, "bodies/case.srj": self.answer, "UnionJena.java": b"toy"}

    def take(self, name, cap=4096):
        if len(self.files[name]) > cap:
            raise ValueError("size")
        return self.files[name]

    def evaluate(self):
        return replay.evaluation(self, "", self.query, self.boundary, 3, replay.body(self.answer),
                                 "frozen", {"urn:n1", "urn:n2"})


class Replay(unittest.TestCase):
    def test_loader(self):
        transcript, payload, boundary = fixture()
        arcs, result = graph(transcript, payload, boundary)
        self.assertEqual(len(arcs), 3)
        self.assertEqual(result, {"urn:n1", "urn:n2"})
        for bad in (transcript.replace(b"1 1 2", b"1 0 2"), transcript.replace(b"F 3", b"F 2"),
                    transcript.replace(b"B 3", b"B 1"), transcript.replace(b"E 2", b"E 02"),
                    transcript.replace(b"2 1 1", b"2 1 2")):
            self.assertRaises(ValueError, graph, bad, payload, boundary)
        for bad in (payload.replace(b"urn:p1", b"urn:p0"), payload.replace(b"urn:n2", b"urn:n1"),
                    payload.replace(b"urn:n2", b"urn:n3", 1), payload + b"\n"):
            self.assertRaises(ValueError, graph, transcript, bad,
                              boundary | dict(graph=sha(bad), nt_bytes=len(bad)))

    def test_bodies(self):
        good = answer(["urn:a", "urn:b"])
        self.assertEqual(replay.body(good), replay.body(answer(["urn:b", "urn:a"])))
        self.assertNotEqual(replay.body(good), replay.body(answer(["urn:%61", "urn:b"])))
        for bad in (good.replace(b'"uri"', b'"literal"'), good.replace(b'"uri"', b'"bnode"'),
                    good.replace(b'"type":', b'"type":"uri","type":'), answer(["urn:a", "urn:a"]),
                    answer(["bad"]), answer(["urn:a b"]), answer(["urn:a>"]), good[:-3]):
            self.assertRaises(ValueError, replay.body, bad)

    def test_ledger(self):
        ToyLedger().evaluate()
        for before, after in ((b"5.4.0", b"5.3.0"), (b"true", b"false"), (b"\t3\t0\n", b"\t3\t1\n"),
                              (b"\tok\t", b"\trejected\t"), (b"end\t0", b"end\t1")):
            ledger = ToyLedger()
            ledger.files["arq.out"] = ledger.files["arq.out"].replace(before, after)
            self.assertRaises(ValueError, ledger.evaluate)
        for key, value in (("exit", 1), ("timeout", True), ("peak_darwin_bytes", 1 << 33)):
            ledger = ToyLedger()
            event = dict(exit=0, timeout=False, peak_darwin_bytes=1200)
            event[key] = value
            ledger.files["arq.exit"] = encode(event)
            self.assertRaises(ValueError, ledger.evaluate)

    def test_impossible_totals(self):
        eligibility(10, 11, 2, 1)
        for values in ((10, 10, 2, 1), (10, 14, 1, 2), (3, 5, 0, 2), (12, 11, 12, 1), (1, 2, 1, 1)):
            self.assertRaises(ValueError, eligibility, *values)

    def test_public_counts(self):
        result = parse(Path(__file__).with_name("record.json").read_bytes())
        check(result)
        for field, key, value in (("qualification", "graph_warnings", 1), ("totals", "removed", 0),
                                  ("deletions", "source", 1), ("qualification", "complete", 3)):
            bad = deepcopy(result)
            bad[field][key] = value
            self.assertRaises(ValueError, check, bad)
        self.assertRaises(ValueError, check, result | {"cases": list(reversed(result["cases"]))})
        self.assertRaises(ValueError, check, result | {"typed": "b"*64})


if __name__ == "__main__":
    unittest.main()
