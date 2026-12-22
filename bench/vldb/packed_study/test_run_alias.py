"""Direct subset and terminal reset enumeration for zero-payload directory aliases."""
from itertools import product
from random import Random
import unittest

from run_alias import BRIDGE, FREE, OVERHEADS, admit, bill, select
from sweep_keys import active
from test_carry_cuts import packed
from test_wd_carry import keys, requests


def outcomes(ordered, widths, cost, cap, mask):
    choices = [(0, 1) if i and ordered[i-1][-1] == ranks[0] else (0,)
               for i, ranks in enumerate(ordered)]
    for skip in product(*choices):
        calls = payload = 0
        for key, clip in zip(ordered, skip):
            used = key[clip:]
            natural = tuple(widths[i] for i in used)
            direct = tuple(widths[i] for i in used if not mask[i])
            delta = requests(direct, cap)+len(used)-len(direct)-requests(natural, cap)
            if delta < 0:
                raise AssertionError("total calls decreased")
            calls += delta
            payload += sum(cost[i]-widths[i] for i in used if mask[i])
        yield calls, payload


def exact(counts, links, widths, costs, cap):
    ordered = keys(counts, links)
    slots = [(0, 1) if d else (0,) for d in costs]
    best = {(fee, safe): 0 for fee in OVERHEADS for safe in (True, False)}
    for mask in product(*slots):
        valid = not any(extra for extra, _ in outcomes(ordered, widths, costs, cap, mask))
        if valid:
            acceptable = all(d <= w for d, w, x in zip(costs, widths, mask) if x)
            for fee, protect in best:
                if acceptable or not protect:
                    storage = sum(w-fee for w, x in zip(widths, mask) if x)
                    best[fee, protect] = max(best[fee, protect], storage)
    return best


def compare(test, counts, links, widths, costs, cap):
    ordered = keys(counts, links)
    oracle = exact(counts, links, widths, costs, cap)
    words = packed(counts, links, widths, costs)
    spans = active(words, cap)
    offers, _ = admit(words, spans, cap)
    for (fee, safe), optimum in oracle.items():
        mask, report = select(words, spans, cap, offers, safe, fee)
        test.assertLessEqual(report["saving"], optimum)
        test.assertGreaterEqual(report["upper"], optimum)
        if not report["unresolved"]:
            test.assertEqual(optimum, report["saving"])
        physical = bill(words, mask, cap)
        charged = [delta for _, delta in outcomes(ordered, widths, costs, cap, mask)]
        test.assertEqual(physical["delta_bytes"], [min(charged), max(charged)])
        for mode in (0, 1):
            prev = None
            calls = pc = dc = donor = 0
            for ranks in ordered:
                served = ranks[int(mode and prev == ranks[0]):]
                inline = tuple(widths[i] for i in served if not mask[i])
                calls += requests(inline, cap)
                pc += sum(inline)
                dc += len(served)-len(inline)
                donor += sum(costs[i] for i in served if mask[i])
                prev = ranks[-1]
            tags = ("primary_calls", "primary_bytes", "donor_calls", "donor_bytes")
            test.assertEqual([physical[name][mode] for name in tags], [calls, pc, dc, donor])
        if safe:
            test.assertLessEqual(max(charged), 0)
    return offers


class Aliases(unittest.TestCase):
    def test_every_reset(self):
        gen = Random(5892)
        for _ in range(200):
            n = gen.randint(1, 7)
            counts = [gen.choice((1, 1, 1, 2, 2)) for _ in range(n)]
            links = [gen.getrandbits(1) for _ in range(n-1)]
            widths = [gen.randint(27, 50) for _ in counts]
            donors = [gen.choice((0, 27, 34, 50, 100, w)) for w in widths]
            compare(self, counts, links, widths, donors, gen.randint(100, 124))

    def test_covered_standalone(self):
        self.assertEqual(compare(self, [1], [], [27], [27], 100), bytes([FREE]))
        self.assertEqual(compare(self, [6], [], [40], [45], 100), bytes([FREE]))
        self.assertEqual(compare(self, [1, 1], [1], [50, 50], [30, 30], 100), bytes(2))

    def test_bridge_and_clipped_refusal(self):
        offers = compare(self, [1, 1, 3, 1, 1], [1]*4, [40]*5, [0, 0, 30, 0, 0], 100)
        self.assertEqual(offers, bytes([0, 0, BRIDGE, 0, 0]))
        offers = compare(self, [2, 1, 1], [1, 1], [40]*3, [0, 30, 0], 100)
        self.assertEqual(offers, bytes(3))

    def test_multiple_calls_remain_open(self):
        widths = [31, 31, 27, 50, 49, 49, 42, 31, 34, 31, 36, 34, 50, 29, 50]
        costs = [0]*12+[37, 0, 37]
        offers = compare(self, [1]*15, [1]*14, widths, costs, 100)
        words = packed([1]*15, [1]*14, widths, costs)
        _, row = select(words, active(words, 100), 100, offers, True, 0)
        self.assertEqual((row["unresolved"], row["saving"], row["upper"]), (1, 50, 100))

    def test_contact_and_primary_packing(self):
        words = packed([1, 3, 1, 1], [1, 1, 1], [40]*4, [0, 45, 0, 0])
        physical = bill(words, [0, 1, 0, 0], 100)
        self.assertEqual(physical["donor_calls"], [3, 1])
        self.assertEqual(physical["primary_calls"], [2, 2])
        self.assertEqual(physical["primary_bytes"], [120, 120])
        self.assertEqual(physical["delta_bytes"], [5, 15])
        words = packed([1]*3, [1, 1], [40]*3, [0, 45, 0])
        self.assertEqual(bill(words, [0, 1, 0], 100)["primary_calls"], [1, 1])

    def test_bounds(self):
        with self.assertRaisesRegex(ValueError, "half-cap"):
            active([51 << 23], 100)
        with self.assertRaisesRegex(ValueError, "projection"):
            bill([35 << 23], [1], 100)


if __name__ == "__main__":
    unittest.main()
