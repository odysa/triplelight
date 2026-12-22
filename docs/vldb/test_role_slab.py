"""Exercise exact descriptor budgets, retained owner tags and terminal pressure."""

from collections import Counter
import json
from random import Random
from unittest import TestCase

from . import role_slab as model, role_slab_cases as cases


def pool(width, name, header):
    if name == "indexed":
        return model.Indexed(width, header, Counter())
    return model.Side(width, header, name, Counter())


class Segments(TestCase):
    def test_descriptor_overlap(self):
        smallest = 1 << 20
        for axis in range(1, 129):
            costs = {model.dense.front.header(k) for k in range(axis, 129)}
            for h in costs:
                old = 0
                for n in range(1, axis+1):
                    new = model.dense.slots(n)
                    if new == old:
                        continue
                    gap = 336+(24+h)*(new-old)-24*min(new, axis)
                    smallest = min(smallest, gap)
                    old = new
        self.assertEqual(smallest, 112)

    def test_capacity(self):
        for width in range(1, 129):
            for h in {model.dense.front.header(k) for k in range(width, 129)}:
                for reserve in {model.dense.slots(k) for k in range(1, width+1)}:
                    prev = 0
                    for a in range(1+min(reserve, width)):
                        q = model.bound(width, reserve, a, h)
                        self.assertTrue(max(prev, a) <= q <= width)
                        residual = 336*a+(24+h)*reserve-24*min(reserve, width)-(336+h)*q
                        self.assertGreaterEqual(residual, 0)
                        if q < width:
                            self.assertLess(residual, 336+h)
                        prev = q

    def test_all_owners_closed(self):
        for rule in ("indexed", "bounded", "drop1", "lazy"):
            side = pool(128, rule, 32)
            for i in reversed(range(128)):
                side.change(0, i)
            for i in range(128):
                side.change(1, i)
            self.assertEqual(max(side.forward), 255)
            last = side.forward.index(255)
            self.assertEqual(side.resolve(last), (True, 127))
            other = last ^ 64
            side.change(2, other)
            self.assertIsNone(side.resolve(other))
            self.assertTrue(side.resolve(last)[0])
            side.change(0, other)
            self.assertFalse(side.resolve(other)[0])

    def test_holes_and_ownership(self):
        random = Random(34261)
        for width in (1, 3, 8, 15, 32, 33, 64, 65, 112, 128):
            for rule in ("bounded", "lazy", "drop1", "safe4", "indexed"):
                side = pool(width, rule, model.dense.front.header(width))
                owners = {}
                for step in range(320):
                    rank = random.randrange(width)
                    old = side.payload()[1]
                    if rank not in owners:
                        op = 0
                        owners[rank] = False
                    elif not owners[rank] and random.randrange(3):
                        op = 1
                        owners[rank] = True
                    else:
                        op = 2
                        del owners[rank]
                    _, new = side.change(op, rank)
                    live, usable = side.payload()
                    allowed, cap = side.control()
                    self.assertLessEqual(live, allowed)
                    self.assertLessEqual(max(usable, old+new if new else 0), cap)
                    if step % 11 == 0:
                        for i in range(width):
                            observed = side.resolve(i)
                            self.assertEqual(None if observed is None else observed[0], owners.get(i))

    def test_live_layout(self):
        inputs = model.access.PACKET
        observed = model.audit(model.dense.trace.read(), json.loads(inputs.read_bytes()))
        self.assertEqual(observed, json.loads(inputs.with_name("slab-results.json").read_bytes()))
        result = observed["panels"]["turn-tight"]
        self.assertEqual(result["openings"], result["pages"]+result["park_reuse"])
        self.assertEqual((result["pages"], result["park_denied"]), (6572, 140))

    def test_two_pressures(self):
        raw = cases.run()
        path = model.access.PACKET.with_name("slab-cases.json")
        self.assertEqual(raw, json.loads(path.read_bytes()))
        renewal = raw["pulse-14-Meeting"]["bids"]
        self.assertEqual(renewal["keep1"]["steady"], 1344)
        self.assertEqual(renewal["keep1"]["with_slots"], 1248)
        self.assertEqual(renewal["turn-tight"]["park_denied"], 1)
        self.assertEqual(renewal["turn-tight"]["steady"], 1168)
        self.assertEqual(raw["pulse-15-Meeting"]["bids"]["turn-tight"]["pages"], 3)
        clipped = raw["product-40-Meeting"]["bids"]
        self.assertEqual(clipped["keep1"]["steady"], 6304)
        self.assertEqual(clipped["turn-tight"]["steady"], 5616)
