"""Price prefix work, chronological first contributions and both directional routes."""

from copy import deepcopy
import json
from itertools import permutations, product
from unittest import TestCase

from . import role_prepare as prep, role_startup as startup


def insertions(order, active):
    """An independent sorted index that really moves the inserted ordinals."""
    keys = []
    compares = moves = 0
    for x in order:
        a, b = 0, len(keys)
        attempt = active and bool(keys)
        if attempt:
            compares += 1
            if x > keys[-1]:
                a = b
        while a < b:
            point = (a+b)//2
            if attempt and point == len(keys)-1:
                b = point
                continue
            compares += 1
            if keys[point] < x:
                a = point+1
            else:
                b = point
        keys.insert(a, x)
        moves += 1 + len(keys)-1-a
    assert keys == sorted(order)
    return compares, moves+len(keys)


class Setup(TestCase):
    def test_explicit_insertions(self):
        for n in range(8):
            for order in permutations(range(n)):
                with self.subTest(order=order):
                    slots = prep.axis(order, n)
                    for active, method in enumerate(("binary", "append")):
                        self.assertEqual((prep.charge([slots], method), slots[1]),
                                         insertions(order, bool(active)))
                    ascending = tuple(sorted(order)) == order
                    self.assertEqual(slots[2], 0 if ascending else slots[1])
                    for method in ("prefix", "budget", "shared"):
                        paid = prep.charge([slots], method)
                        self.assertLessEqual(paid, 1+sum(row.plain for row in slots[0]))
                        if ascending:
                            self.assertEqual(paid, max(0, n-1))

    def test_reserve_across_directions(self):
        groups = [prep.axis(order, 4) for order in permutations(range(4))]
        for pair in product(groups, repeat=2):
            baseline = prep.charge(pair, "binary")
            self.assertLessEqual(prep.charge(pair, "budget"), baseline+2)
            self.assertLessEqual(prep.charge(pair, "shared"), baseline+1)
        worst = prep.axis([0, 2, 3, 1], 4)
        pair = [worst, worst]
        self.assertEqual([prep.charge(pair, method) for method in ("binary", "shared", "budget")],
                         [8, 9, 10])
        descending = [prep.axis(list(reversed(range(128))), 128)]
        self.assertEqual(prep.charge(descending, "append")-prep.charge(descending, "binary"), 125)

    def test_implicit_maps_and_empty_owners(self):
        self.assertEqual(prep.axis([0, 1, 2], 3)[2], 0)
        self.assertEqual(prep.axis([0, 1, 2], 4)[2], 6)
        self.assertEqual(prep.axis([1, 0, 2], 3)[2], 7)
        for order in ([0, 0, 2], [1], [0, 1, 2, 3]):
            with self.assertRaises(ValueError):
                prep.axis(order, 3)

    def test_payback(self):
        for setup, saving in product(range(17), range(-8, 8)):
            answer = next((i for i in range(1, 19) if i*saving >= setup), None)
            self.assertEqual(prep.payback(setup, saving), answer)


class Accounting(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = json.loads(startup.PACKET.read_bytes())
        cls.report = startup.verify(cls.receipt)

    def test_three_dispatch_widths(self):
        for n, expected in ((0, 16), (16, 16), (32, 16), (33, 24), (64, 24), (65, 40), (128, 40)):
            self.assertEqual(startup.header(n, True), expected)
            self.assertEqual(startup.header(n, False), 16 if n <= 16 else 48)
        with self.assertRaises(ValueError):
            startup.header(129, True)

    def test_joint_cuts(self):
        active = {(2, 0): (80, 96), (1, 1): (96, 128)}
        price = dict(capacity=48, growth=96, occupied=24)
        self.assertEqual(startup.mixed(price, active, (40, 16), 0), 184)
        self.assertEqual(startup.mixed(price, active, (40, 16), 1), 232)
        self.assertEqual(startup.mixed(price, {}, (40, 16), 1), 96)
        self.assertEqual(self.report["mixed/headers"]["capacity_split_less"], 144)
        self.assertEqual(self.report["mixed/headers"]["capacity_split_equal"], 48)

    def test_registered_totals(self):
        ordinary = self.report["panels"]
        extra = self.report["extras"]
        self.assertEqual((ordinary["full_less"], ordinary["first_less"]), (1176, 288))
        self.assertEqual((extra["full_less"], extra["first_less"]), (414, 326))
        self.assertEqual((ordinary["stable"], extra["stable"]), (1176, 894))
        self.assertEqual(self.report["wide"]["n"], 16)
        report = prep.verify()
        self.assertEqual(report["first_panels"]["budget_repeat_never"], 624)
        self.assertEqual(report["panels"]["budget_less"], 1248)
        self.assertEqual(report["panels"]["shared_more"], 8)
        self.assertEqual(report["extras"]["prefix_over"], 20)

    def test_refuse_contaminated_registration(self):
        damaged = deepcopy(self.receipt)
        name = next(iter(damaged["panels"]))
        words = damaged["panels"][name][0].split()
        index = 3 + startup.FIELDS.index("first_leaders")
        words[index] = str(1 + int(words[3+startup.FIELDS.index("leaders")]))
        damaged["panels"][name][0] = " ".join(words)
        with self.assertRaises(ValueError):
            startup.verify(damaged)
