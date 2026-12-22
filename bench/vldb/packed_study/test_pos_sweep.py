"""Joint per-key exactness and all-reset certificates against exhaustive small schedules."""
from itertools import product
from random import Random
import unittest

from sweep_budget import END, HIGHEST, choose, local, slope
from sweep_keys import active, charge, reductions
from sweep_strict import contacts, match
from test_carry_cuts import packed
from test_wd_carry import keys, requests


def profile(ordered, widths, donors, bits, cap):
    """Primary and donor deltas from direct partitions of every explicit interval."""
    def fees(ranks):
        prior = tuple(widths[i] for i in ranks)
        now = tuple(22 if bits[i] else widths[i] for i in ranks)
        extra = sum(bits[i]*donors[i] for i in ranks)+sum(now)-sum(prior)
        calls = sum(bits[i] for i in ranks)+requests(now, cap)-requests(prior, cap)
        return extra, calls
    result, old = [], None
    for interval in ordered:
        whole = fees(interval)
        tail = fees(interval[1:]) if interval[0] == old else whole
        result.append((whole, tail))
        old = interval[-1]
    return result


def oracle(counts, links, widths, donors, cap, call):
    ordered = keys(counts, links)
    pools = [(0, 1) if d else (0,) for d in donors]
    best = dict(calls=0, strict=0, surrogate=0, actual=0, possible=0)
    for bits in product(*pools):
        pairs = profile(ordered, widths, donors, bits, cap)
        saved = sum((w-22)*b for b, w in zip(bits, widths, strict=True))
        values = [{d+call*n for d, n in pair} for pair in pairs]
        # A cut is a separate choice at each boundary. Enumerate all actual alternatives.
        worst = max(map(sum, product(*values)))
        surrogate = sum(bit*max(v := d+call+22-w, m*v)
                        for bit, d, w, m in zip(bits, donors, widths, counts, strict=True))
        good = all(n <= 0 for pair in pairs for _, n in pair)
        limits = dict(calls=good, strict=good and all(d <= 0 for pair in pairs for d, _ in pair),
                      actual=worst <= 0, surrogate=surrogate <= 0)
        for name, eligible in limits.items():
            if eligible:
                best[name] = max(best[name], saved)
        best["possible"] = max(best["possible"], surrogate-worst)
    return best


def check(test, counts, links, widths, donors, cap, call):
    words = packed(counts, links, widths, donors)
    intervals = active(words, cap)
    ordered = keys(counts, links)
    answer = oracle(counts, links, widths, donors, cap, call)
    votes = bytearray(len(words))
    mask = bytearray(len(words))
    contacts(words, intervals, votes, cap)
    for byte_guard, name in ((False, "calls"), (True, "strict")):
        report = match(words, intervals, votes, mask, byte_guard)
        test.assertLessEqual(report["saving"], answer[name])
        test.assertLessEqual(answer[name], report["upper"])
        test.assertEqual(sum((w-22)*x for w, x in zip(widths, mask, strict=True)), report["saving"])
        for pair in profile(ordered, widths, donors, mask, cap):
            for d, n in pair:
                test.assertEqual(n, 0)
                if byte_guard:
                    test.assertLessEqual(d, 0)
    gains = reductions(words, bytearray(bool(d) for d in donors), intervals, cap)
    extra = call*sum(max(pair) for pair in gains.values())
    test.assertGreaterEqual(extra, answer["possible"])
    base, reserve = local(words, mask, call)
    test.assertEqual(charge(words, mask, intervals, call, cap)["adverse"], 0)
    plan = choose(words, mask, call, base, reserve, extra)
    test.assertLessEqual(plan["saving"], answer["surrogate"])
    test.assertLessEqual(answer["surrogate"], plan["safe_upper"])
    test.assertLessEqual(answer["actual"], plan["true_upper"])
    detail = charge(words, mask, intervals, call, cap)
    pairs = profile(ordered, widths, donors, mask, cap)
    possible = [{d+call*n for d, n in pair} for pair in pairs]
    test.assertEqual(detail["worst"], max(map(sum, product(*possible))))
    test.assertEqual(detail["best"], min(map(sum, product(*possible))))
    test.assertEqual(detail["adverse"], sum(max(v)>0 for v in possible))
    test.assertLessEqual(detail["worst"], -plan["residue"])
    test.assertGreaterEqual(detail["worst"], -plan["residue"]-extra)
    return answer


class Guarantees(unittest.TestCase):
    def test_physical_controls(self):
        from sweep_worker import ROOT, controls, wire
        result = dict(controls())
        self.assertEqual(wire(result)+b"\n", (ROOT/"sweep-controls.json").read_bytes())
        self.assertEqual(len(result), 6)
        for name, row in result.items():
            for case in row["strict"].values():
                self.assertEqual(case["selection"]["upper"], 0)
            if name != "synthetic-v5":
                for entry in row["robust"].values():
                    self.assertEqual(entry["selection"]["true_upper"], 0)

    def test_boundary_match(self):
        best = check(self, [1, 1, 2, 1, 1], [1]*4, [40, 40, 60, 40, 40],
                     [0, 0, 27, 0, 0], 128, 64)
        self.assertEqual(best["strict"], 38)
        filtered = check(self, [1, 1, 2, 1, 1], [1]*4, [40, 40, 60, 40, 40],
                         [0, 0, 39, 0, 0], 128, 0)
        self.assertEqual((filtered["strict"], filtered["calls"]), (0, 38))

    def test_all_reset_difference(self):
        counts, links = [2, 2], [1]
        words = packed(counts, links, [40, 60], [27, 27])
        report = charge(words, [1, 1], [], 0, 128)
        self.assertEqual((report["separate"], report["full"]), (-4, -2))
        self.assertEqual((report["worst"], report["best"]), (7, -13))
        best = check(self, counts, links, [40, 60], [27, 27], 128, 0)
        self.assertEqual(best["actual"], 38)

    def test_adversarial_and_seeded(self):
        gen = Random(4819312)
        for case in range(100):
            n = gen.randint(2, 7)
            counts = [gen.choice((1, 1, 1, 2, 3)) for _ in range(n)]
            links = [gen.choice((0, 1, 1, 1)) for _ in range(n-1)]
            widths = [gen.randint(27, 96) for _ in range(n)]
            donors = [gen.choice((0, 27, 37, 61, 89)) for _ in range(n)]
            check(self, counts, links, widths, donors, 192, [0, 1, 7, 64, 256][case % 5])

    def test_screen_refuses_tiny_cap(self):
        bad = packed([1]*3, [1]*2, [29, 54, 29], [0, 65, 0])
        with self.assertRaisesRegex(ValueError, "half-cap"):
            active(bad, 80)

    def test_shortfall_and_tie(self):
        # Equal rational prices within one boundary bucket do not imply equal item costs.
        words = packed([1]*4, [0]*3, [60, 52, 62, 82], [27, 40, 53, 80])
        mask = bytearray(len(words))
        saving, reserve = local(words, mask, 0)
        out = choose(words, mask, 0, saving, reserve, 0)
        self.assertLessEqual(out["safe_upper"]-out["saving"], HIGHEST-1)
        self.assertEqual(slope(10, 30), slope(20, 60))
        self.assertLess(slope(256*(12342+256-5), 5), END)
        self.assertLess(slope(HIGHEST-2, HIGHEST-1), slope(HIGHEST-1, HIGHEST))
        # A one-byte extension of the denominator range already causes a collision.
        self.assertEqual(slope(HIGHEST-1, HIGHEST), slope(HIGHEST, HIGHEST+1))


if __name__ == "__main__":
    unittest.main()
