"""Compare each merged list prefix with separately sorted literal evidence."""

from itertools import product
from unittest import TestCase

from . import role_front as front


def partitions(ids):
    if not ids:
        yield {}
        return
    v = ids[-1]
    for partial in partitions(ids[:-1]):
        yield {**partial, v: []}
        for head, aliases in partial.items():
            yield {**partial, head: [*aliases, v]}


def audit():
    totals = [0, 0, 0, 0]
    for n in range(7):
        ids = [0, 1, 2, (1 << 63)-1, 1 << 63, (1 << 64)-1][:n]
        for groups in partitions(ids):
            owner = {v: h for h, tail in groups.items() for v in [h, *tail]}
            aliases = sorted(set(ids)-groups.keys())
            for masks in product(range(3), repeat=len(aliases)):
                raw = {v for v, m in zip(aliases, masks, strict=True) if m > 0}
                keep = {v for v, m in zip(aliases, masks, strict=True) if m == 2}
                events = list(front.merge(groups, keep, raw))
                ordered = sorted(groups.keys() | keep)
                predecessors = []
                for head, members in groups.items():
                    visible = [head, *[x for x in members if x in raw]]
                    predecessors.extend(visible[:-1])
                if [(h, v) for h, v, _ in events] != [(owner[v], v) for v in ordered]:
                    raise AssertionError("different literal tape")
                totals[0] += 1
                for (h, v, costs), stop in zip(events, ordered, strict=True):
                    prefix = {x for x in ordered if x <= stop}
                    if costs["alias"] != sum(x <= stop for x in raw):
                        raise AssertionError("different paid tape")
                    if costs["pushes"] != sum(x < stop for x in predecessors):
                        raise AssertionError("early or missing alias read")
                    known = {owner[x] for x in prefix}
                    for target in ids:
                        # All members of a reached owner have the same incoming fiber.
                        direct = owner[target] in known and v >= target
                        expected = target <= stop and owner[target] in groups
                        if direct != expected:
                            raise AssertionError("different direct test at visible cut")
                    totals[1] += 1
                    totals[2] += len(ids)
                    totals[3] += int(h != v and v == groups[h][-1])
    return tuple(totals)


class MergeCut(TestCase):
    def test_pauses(self):
        self.assertEqual(audit(), (6691, 24410, 143378, 3992))

    def test_head_zero_and_terminal_alias(self):
        last = (1 << 64)-1
        events = list(front.merge({0: [1, 2], last: []}, {2}))
        self.assertEqual([(h, v) for h, v, _ in events], [(0, 0), (0, 2), (last, last)])
        self.assertEqual(events[1][2]["suppressed"], 1)
        self.assertEqual(events[1][2]["terminal"], 1)
        self.assertEqual(front.decode(front.encode(None, last, 2)), (None, last, 2))

    def test_filtered_span_and_head_order(self):
        groups = {0: [1, 3, 6, 8], 2: [4, 5], 7: []}
        tape = list(front.merge(groups, {4, 5}, {3, 4, 5}))
        self.assertEqual([(h, v) for h, v, _ in tape], [(0, 0), (2, 2), (2, 4), (2, 5), (7, 7)])
        self.assertEqual(tape[-1][2]["pushes"], 3)
        self.assertEqual(tape[-1][2]["suppressed"], 1)

    def test_bad_cut(self):
        with self.assertRaises(ValueError):
            front.encode(None, 0, 0)
        with self.assertRaises(ValueError):
            front.encode((0, 0, 0), None, 2)
        with self.assertRaises(ValueError):
            front.decode((2, 2, 0, 1, 1))

    def test_dense_and_wide_dispatch(self):
        for width, expected in [(0, 8), (32, 8), (33, 16), (64, 16), (65, 32),
                                (128, 32), (129, 16)]:
            self.assertEqual(front.header(width), expected)
            self.assertEqual(front.header(width, True), expected if width <= 128 else 8)
