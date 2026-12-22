"""Independent comparison splits and logical record addresses for four rank searches."""

from collections import Counter
import json
from unittest import TestCase

from . import role_probe_book as model, role_probe_native as native
from .role_costs import require


def totals(books):
    results = {}
    for (family, _name, _key), sample in native.profiles().items():
        for book in books:
            price, table, addresses, work = book.measure(sample)
            require(price["comparisons"]+price["probes"] <= work["dynamic"], "dynamic ceiling")
            require(table["logical_bytes"] == work["logical_bytes"], "address accounting")
            entry = results.setdefault((family, book.arm), (Counter(), set()))
            entry[0].update(work)
            entry[1].update(addresses)
    return results


class Lookup(TestCase):
    @classmethod
    def setUpClass(cls):
        pool, _ = model.selective.model.shapes()
        cls.fixed = model.Book("aligned", model.selective.encode(pool, False))
        cls.packed = model.Book("dense", model.selective.encode(pool, True))
        cls.safe = model.Book("safe", model.generate("safe"))
        cls.clipped = model.Book("clipped", b"")

    def test_holes_and_ends(self):
        for n, m in ((3, 3), (11, 9), (47, 37), (65, 63), (128, 128), (128, 9), (128, 127)):
            for y in range(2*m+1):
                a, b = (q.lookup(n, m, y) for q in (self.fixed, self.packed))
                self.assertEqual(a.pivots, b.pivots)
                self.assertEqual(a.scheduled, b.scheduled)
                self.assertEqual(a.count(m), b.count(m))
                width = sum(v[2] for v in a.reads)
                code = int(11 <= n and 9 <= m < n)
                steps = len(a.pivots)
                if not a.scheduled:
                    self.assertEqual(a.pivots, model.clipped(n, m, y))
                    self.assertEqual(width, code)
                    continue
                rights = sum(y > 2*p+1 for p in a.pivots[:-1])
                self.assertEqual(width, 1+2*(1+rights)+4*steps)
                self.assertEqual(sum(v[2] for v in b.reads), 1+6*steps)

    def test_controls(self):
        for b in (self.fixed, self.packed, self.safe, self.clipped):
            with self.assertRaisesRegex(ValueError, "immutable"):
                model.Book(b.arm, b.payload+b"\x00")
            with self.assertRaisesRegex(ValueError, "shape"):
                b.lookup(3, 3, 7)
            with self.assertRaisesRegex(ValueError, "frequency"):
                b.measure("3 3 4 3 3 0")
            a, _, offsets, _ = b.measure("0 0 0 2 0 7 0 2 0 2 2 9")
            self.assertFalse(offsets)
            self.assertEqual(a, dict(comparisons=18, probes=0))

    def test_frozen_addresses(self):
        result = totals([self.clipped, self.safe, self.fixed, self.packed])
        old = json.loads(model.baseline.PACKET.read_bytes())["groups"]
        other = model.baseline.PACKET.with_name("selective-profile.json")
        selected = json.loads(other.read_bytes())["groups"]
        for (family, arm), (cost, locations) in result.items():
            policy = "selective" if arm in ("aligned", "dense") else arm
            self.assertEqual(cost["comparisons"]+cost["probes"], selected[family][policy])
            if arm == "safe":
                self.assertEqual(cost["logical_bytes"], old[family]["table_bytes"])
            elif policy == "selective":
                self.assertEqual(cost["logical_bytes"], selected[family][arm+"_bytes"])
            expected = dict(panels=dict(clipped=0, safe=788, aligned=227, dense=198),
                            extras=dict(clipped=0, safe=897, aligned=0, dense=0))
            self.assertEqual(sum(size for _, size in locations), expected[family][arm])
