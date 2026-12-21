"""Independent checks for ordered anti-join diagnostic accounting."""
from dataclasses import dataclass
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from extrema import ARMS, QUERIES, XSD, mirror, order, target, verify, witnesses
from prepare import SIZES, digest
from relations import TERMS


@dataclass(frozen=True)
class Year:
    value: str
    datatype = SimpleNamespace(value=XSD + "integer")


class Extrema(unittest.TestCase):
    def test_multiplicity(self):
        graph = SimpleNamespace(
            docs={"a": {1, 2}, "b": {1}, "c": {1}, "d": {1}},
            people={"a": {"i"}, "b": {"i"}, "c": {"i", "j"}, "d": {"k"}},
            fields={TERMS + "issued": {"a": [Year("2")], "b": [Year("02")],
                                       "c": [Year("3")], "d": [Year("1")]}},
            names={"i": {"x", "y"}, "j": {"x"}, "k": set()})
        # The right has four i witnesses, one j and one k. The left has
        # eight i witnesses, one j and zero k. Two later i rows each find
        # three earlier witnesses. Multiplicity survives the final filter.
        self.assertEqual(witnesses(graph), dict(left=9, right=6, product=54,
                                               matching=33, earlier=6, groups=2,
                                               tied=1, survivors=7))

    def test_scope(self):
        self.assertEqual(sum(len(order(n)) * len(QUERIES) for n in SIZES), 18)
        self.assertEqual(set(order(100_000)), set(ARMS))
        for body in (b"ASK {}", b"SELECT * WHERE {}", b"SELECT ?x ?y ?z WHERE {}"):
            with self.assertRaises(ValueError):
                mirror(body)

    def test_count_signature(self):
        def expected(n):
            return target({"relations": {"answers": {"q6": {"rows": n}}}}, "count")

        self.assertEqual(expected(17)["variables"], ["total"])
        self.assertEqual(expected(17)["rows"], 1)
        self.assertNotEqual(expected(18)["sha256"], expected(17)["sha256"])

    def test_release(self):
        path = Path(__file__).resolve().parents[2] / "results/system-sp2-v1/extrema.json"
        self.assertEqual(digest(path), "b4556ef444a6d458925122bf53b529be6b7e69a7b5e9172e3c6304cf6779c909")
        report = json.loads(path.read_bytes())
        verify(report)
        self.assertEqual(report["protocol"]["worker"]["revision"], "498e84caf63c6783508c04ed45ba201d93cc34e6")
        for n in SIZES:
            p = report["panels"][str(n)]
            for a in p["attempts"]:
                expected = "timeout" if n > 10_000 and a["phase"] == "off" else "ok"
                self.assertEqual(a["status"], expected)
                self.assertEqual(a["peak_sampled_scratch_bytes"], 0)
            for query in QUERIES:
                digests = {a["body_sha256"] for a in p["attempts"]
                           if a["query"] == query and a["status"] == "ok"}
                self.assertEqual(len(digests), 1)
            for ledger, plan in zip(p["charges"], p["plans"], strict=True):
                self.assertEqual(ledger["peak_reserved_bytes"], plan["required"])
                self.assertEqual(ledger["refusals"], 0)
                self.assertEqual(ledger["spill_bytes"], 0)
        self.assertEqual(report["panels"]["1000000"]["witnesses"],
                         dict(earlier=82_152, groups=40_766, left=66_745, matching=312_247,
                              product=4_454_895_025, right=66_745, survivors=62_948, tied=14_541))

    def test_reject_changes(self):
        path = Path(__file__).resolve().parents[2] / "results/system-sp2-v1/extrema.json"
        for step in range(5):
            record = json.loads(path.read_bytes())
            panel = record["panels"]["10000"]
            if step == 0:
                panel["attempts"].pop()
            elif step == 1:
                panel["attempts"][0]["answer"]["sha256"] = "0" * 64
            elif step == 2:
                panel["plans"][0]["groups"] += 1
            elif step == 3:
                panel["charges"][1]["reserved_bytes"] = 1
            else:
                panel["witnesses"]["right"] += 1
            with self.assertRaises(ValueError):
                verify(record)
