"""Independent checks for ordered anti-join diagnostic accounting."""
from dataclasses import dataclass
from types import SimpleNamespace
import unittest

from extrema import ARMS, QUERIES, XSD, mirror, order, target, witnesses
from prepare import SIZES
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
