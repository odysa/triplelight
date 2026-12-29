"""Small offline falsification checks. The fixtures contain no benchmark records."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from answers import INTEGER, compare, parse, worker
from verify import band, check_files, digest, encode, order, solve


class Checks(unittest.TestCase):
    def test_boundary_and_algebra(self):
        sizes = [0, 1, 54, 55, 256, 257, 511, 512]
        self.assertEqual([band(n) for n in sizes], "empty short short tail tail phase phase long".split())
        self.assertEqual(solve([({"a": 1, "b": 1}, 35), ({"b": 2}, 25)]), {"a": 7, "b": 5})
        self.assertEqual(solve([({"a": 1}, 0), ({"a": 1, "b": 1}, 0)]), {"a": 0})
        for equations in [[({"a": 2}, 3)], [({"a": 1}, 0), ({"a": 1, "b": 1}, 1)]]:
            with self.assertRaises(ValueError):
                solve(equations)

    def test_orders_and_seals(self):
        for suite, n in [("counts", 280), ("mini", 36)]:
            keys = [str(i) for i in range(n)]
            rows = [order(suite, b, keys) for b in range(6)]
            self.assertEqual(len(set(map(tuple, rows))), 6)
            for a, b in zip(rows[::2], rows[1::2], strict=True):
                self.assertEqual(a, b[::-1])
                self.assertEqual(set(a), set(keys))
            source = {"test": encode(rows)}
            pins = {"test": digest(source["test"])}
            check_files(source, pins)
            for mutation in [{}, {"new": b""}, {"test": encode(rows[::-1])}]:
                with self.assertRaises(ValueError):
                    check_files(mutation, pins)

    def test_typed_bag(self):
        uri = {"type": "uri", "value": "urn:t"}
        row = {"a": uri}
        second = {"b": {"type": "literal", "value": "x", "xml:lang": "en"}}
        arrays = [[uri, None], [uri, None], [None, second["b"]]]
        raw = b'["a", "b"]\n' + b"\n".join(sorted(encode(v).strip() for v in arrays))
        ref = dict(variables=["a", "b"], method="jena-mapped", typed=[3, sha256(raw).hexdigest()])
        good = dict(head=dict(vars=["b", "a"]), results=dict(bindings=[second, row, row]))
        self.assertEqual(compare(encode(good), ref), 3)
        for bad in [[row, second], [row, second, second], [{"a": dict(uri, type="bnode")}, row, second],
                    [row, row, {"b": dict(second["b"], datatype="type")}], [row, row, {"c": uri}]]:
            with self.assertRaises(ValueError):
                compare(encode(dict(good, results=dict(bindings=bad))), ref)
        for raw in (b'{"x":0,"x":1}', b'{"v":NaN}'):
            with self.assertRaises(ValueError):
                parse(raw)

    def test_scalar(self):
        ref = dict(method="hdt-subject-scan", variables=["n"], integer="0")
        atom = dict(type="literal", datatype=INTEGER, value="0")
        for value in ("00", "+0", "1", 0):
            doc = dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=dict(atom, value=value))]))
            with self.assertRaises(ValueError):
                compare(encode(doc), ref)

    def test_worker(self):
        class Capture(dict):
            def __truediv__(self, name):
                return SimpleNamespace(read_bytes=lambda: self[name])

        raw = encode(dict(head=dict(vars=["n"]), results=dict(bindings=[
            dict(n=dict(type="literal", datatype=INTEGER, value="0"))])))
        oracle = dict(q=dict(method="hdt-subject-scan", variables=["n"], integer="0", query_sha256=digest(b"test")))
        job = dict(mode="stock", first_api="http")
        staged = [dict(id="q", query="test")]
        q = dict(id="q", ordinal=0, path="queries/000000.rq", sha256=digest(b"test"))
        plan = dict(queries=[q], mode="stock", api_order=["http", "embedded"], passes=["fresh", "repeat"])
        files = Capture({"plan.json": encode(plan), q["path"]: b"test"})
        entries = []
        for api in plan["api_order"]:
            for phase in plan["passes"]:
                body = f"{api}/{phase}/000000.json"
                files[body] = raw
                entries.append(dict(api=api, ordinal=0, id="q", mode="stock", status="ok", body=body,
                                    sha256=digest(raw), bytes=len(raw), query_sha256=q["sha256"], rows=1,
                                    http_status=200, media="application/sparql-results+json", **{"pass": phase}))
        files["index.jsonl"] = b"".join(map(encode, entries))
        self.assertEqual(worker(files, job, staged, oracle), (4, 4))
        for idx, field, value in [(0, "http_status", 500), (1, "sha256", ""), (2, "rows", True),
                                  (3, "query_sha256", ""), (3, "pass", "fresh")]:
            bad = deepcopy(entries)
            bad[idx][field] = value
            files["index.jsonl"] = b"".join(map(encode, bad))
            with self.assertRaises(ValueError):
                worker(files, job, staged, oracle)
        files["index.jsonl"] = b"".join(map(encode, entries[:-1]))
        with self.assertRaises(ValueError):
            worker(files, job, staged, oracle)


if __name__ == "__main__":
    unittest.main()
