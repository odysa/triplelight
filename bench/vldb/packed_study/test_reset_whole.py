"""Test whole-call certificates against an explicit fixed adversary and subset optima."""
from itertools import product
from random import Random
import unittest
from unittest.mock import patch

from carry_cuts import Trace, regions
from reset_dual import Dual, Outside, components, separated
from reset_whole import Common, observe, tighten
from sweep_budget import local
from sweep_keys import active
from test_carry_cuts import packed
from test_pos_sweep import profile
from test_wd_carry import keys, requests


def schedule(ordered, original, donors, bits, cap, price):
    saved = sum((w-22)*x for w, x in zip(original, bits, strict=True))
    calls = weight = 0
    tail = None
    for ranks in ordered:
        i = ranks[0]
        fresh = bool(donors[i] and donors[i]+price.call > original[i]-22)
        read = ranks[1:] if i == tail and not fresh else ranks
        tail = ranks[-1]
        before = tuple(original[j] for j in read)
        after = tuple(22 if bits[j] else original[j] for j in read)
        calls += requests(before, cap)-requests(after, cap)
        weight += sum(after)-sum(before)+sum((donors[j]+price.call)*bits[j] for j in read)
    return dict(calls=calls, weight=weight, saved=saved)


class Whole(unittest.TestCase):
    def test_six_controls(self):
        import gzip
        import json
        import frame_transfer
        from reset_whole_worker import ROOT, Scratch, fill, price_pattern
        summary = json.loads((ROOT/"sweep-controls.json").read_bytes())
        prices = json.loads(gzip.decompress((ROOT/"reset-controls.json.gz").read_bytes()))
        self.assertEqual(len(summary), 6)
        for name, source in summary.items():
            path = ROOT.parent/"vldb-pos-journal-v1"/name/"frames.gz"
            words, order, _, journal = frame_transfer.load(path, source["rows"])
            self.assertEqual(journal, source["journal"])
            prices_for_layout = prices[name]["priced"]
            spans, intervals = regions(words)[0], active(words)
            scratch = Scratch(order)
            low = source["robust"]["0"]["selection"]["saving"]
            price = Dual(**prices_for_layout["0"]["price"])
            case = fill(words, intervals, scratch.candidate, source["base"], price, 0, low)
            self.assertEqual(case["upper"], 93015 if name == "synthetic-v5" else 0)
            prior = prices_for_layout["64"]
            for g in (80, 143):
                row = price_pattern(words, spans, intervals, scratch, prior, 1, g)
                self.assertEqual(row["status"], "priced")
                self.assertLessEqual(row["score"], prior["minimax"])

    def test_whole_call(self):
        gen = Random(53523)
        for _ in range(300):
            n, cap = gen.randint(2, 7), 192
            counts = [gen.choice((1, 1, 1, 2, 3)) for _ in range(n)]
            links = [gen.choice((0, 1, 1, 1, 1)) for _ in range(n-1)]
            widths = [gen.randint(48, 96) for _ in counts]
            donors = [gen.choice((0, 27, 31, 50, 71)) for _ in counts]
            call, g = gen.choice((1, 7, 34)), gen.choice((1, 80, 286))
            a, b = gen.randrange(31), gen.randint(1, 17)
            price = Dual(call, a, b)
            words = packed(counts, links, widths, donors)
            paths = keys(counts, links)
            spans = regions(words, cap)[0]
            intervals = active(words, cap)
            mask = bytearray(n)
            local(words, mask, call)
            common = Common(price, g)
            x, _ = components(words, spans, common, mask, Trace(), cap)
            rest, fixed = separated(Outside(words, spans), price)
            expected = None
            optimal = 0
            feasible = []
            for bits in product(*[(0, 1) if d else (0,) for d in donors]):
                actual = observe(words, bits, intervals, call, cap)
                raw = schedule(paths, widths, donors, bits, cap, price)
                self.assertEqual(raw, actual)
                w, s, p = raw["weight"], raw["saved"], raw["calls"]
                fee = a*w-b*s-(a+g)*call*p
                expected = fee if expected is None else min(expected, fee)
                if bits == tuple(mask):
                    self.assertEqual(x+fixed, fee)
                costs = profile(paths, widths, donors, bits, cap)
                worst = sum(max(d+call*r for d, r in both) for both in costs)
                self.assertLessEqual(w-call*p, worst)
                if worst <= 0:
                    feasible.append((s, p, w))
                    optimal = max(s, optimal)
            self.assertEqual(expected, x+rest)
            if optimal:
                threshold = gen.randint(1, optimal)
                limit = (-b*threshold-expected)//(g*call)
                for saving, count, w in feasible:
                    if saving >= threshold:
                        self.assertLessEqual(count, limit)
                        self.assertLessEqual(w, call*limit)

    def test_multiset_reduction(self):
        gen = Random(5411)
        trimmed = [0, 0]
        for _ in range(200):
            n = gen.randint(2, 6)
            groups = [(gen.randint(25, 47), gen.randint(4, 20)) for _ in range(3)]
            gains, costs = zip(*groups, strict=True)
            high = gen.randint(0, 300)
            # Extra leading item provides negative weight and a nonzero seed.
            words = packed([1]*(3*n+1), [0]*(3*n),
                           [49+high]+[22+v for v in gains]*n,
                           [27]+[s+w for s, w in groups]*n)
            best = 27+high+max(sum(k*s for k, s in zip(choice, gains, strict=True))
                               for choice in product(range(n+1), repeat=3)
                               if sum(k*w for k, w in zip(choice, costs, strict=True)) <= high)
            price = Dual(0, gen.randint(1, 7), 1)
            mask = bytearray(len(words))
            seed, credit = local(words, mask, 0)
            result = tighten(words, mask, price, seed, credit, best-1)
            self.assertEqual(result["status"], "solved")
            self.assertEqual(result["upper"], best)
            recovered = observe(words, mask, [], 0)
            self.assertEqual(recovered["saved"], best)
            self.assertLessEqual(recovered["weight"], 0)
            for j, key in enumerate(("kept", "dropped")):
                trimmed[j] += result[key]
        self.assertGreater(min(trimmed), 0)

    def test_decline_keeps_input(self):
        words = packed([1, 1], [0], [82, 44], [27, 28])
        mask = bytearray(2)
        seed, credit = local(words, mask, 0)
        original = bytes(mask)
        with patch("reset_integer.STEPS", 0):
            result = tighten(words, mask, Dual(0, 1, 1), seed, credit, seed)
            self.assertEqual(result["status"], "transition_limit")
            self.assertEqual(original, bytes(mask))
        with patch("reset_whole.TYPES", 0):
            result = tighten(words, mask, Dual(0, 1, 1), seed, credit, seed)
            self.assertEqual(result["status"], "type_limit")
            self.assertEqual(original, bytes(mask))


if __name__ == "__main__":
    unittest.main()
