"""Independent prefix accounting, exhaustive small tapes and adversarial boundary cases."""

from collections import Counter
import csv
from copy import deepcopy
from fractions import Fraction as Q
from itertools import accumulate, product
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import analyze
from sample import ALGORITHMS, Interval, Rejection, Tree, feed, slot


GAMES = json.loads((ROOT / "laws.json").read_bytes())
WEIGHTS = [tuple(x["weight"] for x in game["support"]) for game in GAMES]
HARD, = [w for w in WEIGHTS if sum(w) == 60679682819]
EXTRA = [(1,), (1, 1), (1, 3), (1, 1, 2), (3, 1, 4), (1, 2, 3), (4, 1, 3), (1, 1, 1)]


def index(weights, value):
    for i, w in enumerate(weights):
        if value < w:
            return i
        value -= w
    raise ValueError("out of bounds")


def prefix_counts(check, sampler, weights):
    """Expand both children of every live state. Completed prefixes count twice at the next depth."""
    d, m = sum(weights), len(weights)
    start = sampler(weights)
    live = [start] if start.choice is None else []
    done = [int(start.choice == i) for i in range(m)]
    bit_cost = boundary_cost = Q(0)
    for k in range(analyze.HORIZON + 1):
        n = 1 << k
        check.assertEqual(sum(done) + len(live), n)
        check.assertLess(len(live), m)
        scaled = [d * v for v in done]
        if sampler is Interval:
            for state in live:
                check.assertTrue(state.edges and 0 < min(state.edges) <= max(state.edges) < d)
                previous = 0
                for i, x in enumerate(state.edges + [d], state.left):
                    check.assertGreater(x, previous)
                    scaled[i] += x - previous
                    previous = x
            check.assertEqual(len(live), analyze.unresolved(weights, k)[0])
        else:
            check.assertEqual([state.rank for state in live], list(range(len(live))))
            for state in live:
                check.assertEqual(state.remainders, [n*w % d for w in weights])
            if live:
                scaled = [x + r for x, r in zip(scaled, live[0].remainders, strict=True)]
            check.assertEqual(done, [n*w // d for w in weights])
        check.assertEqual(scaled, [n*w for w in weights])
        if k == analyze.HORIZON:
            break
        bit_cost += Q(len(live), n)
        if sampler is Interval:
            boundary_cost += Q(sum(len(s.edges) for s in live), n)
        done = [2*v for v in done]
        expanded = []
        for state, bit in product(live, (0, 1)):
            child = deepcopy(state)
            child.step(bit)
            if child.choice is None:
                expanded.append(child)
            else:
                done[child.choice] += 1
        live = expanded
    if sampler is Interval:
        # At this horizon each surviving boundary occupies a separate prefix forever.
        tail = Q(2*len(live), n)
        check.assertEqual(bit_cost + tail, analyze.interval_mean(weights))
        check.assertEqual(boundary_cost + tail, analyze.updates(weights))
    else:
        low, high = analyze.tree_mean(weights)
        check.assertLessEqual(bit_cost, low)
        check.assertLessEqual(high, bit_cost + Q(2 * (m-1), n))


def independent_costs(curve, r):
    # Each occurrence with multiplicity m contributes one unit of slope at depths 1 through m.
    ends = dict(curve)
    totals = [0] * (r + 1)
    active = 0
    for t in range(r, 0, -1):
        active += ends.get(t, 0)
        totals[t] = active
    return list(accumulate(totals))


def check_ratio(test, game, costs, counts, ratio, witness):
    d = sum(counts)
    # Compare every integer cap to a chord with integer arithmetic. Also require an exact
    # optimum at a named cap to attain the claimed ratio, so the bound is tight.
    known = dict(game["optima"])
    caps = list(known)
    test.assertIn(witness, known)
    paid = [0] * (game["roots"] + 1)
    for count, col in zip(counts, costs, strict=True):
        for t, value in enumerate(col):
            paid[t] += count * value
    test.assertEqual(Q(paid[witness], d * known[witness]), ratio)
    for a, b in zip(caps, caps[1:]):
        left = ratio.denominator * (b-a)
        right = ratio.numerator * d
        for k in range(a, b+1):
            line = (b-k) * known[a] + (k-a) * known[b]
            if left * paid[k] > right * line:
                test.fail(f"uncovered cap {k}")


class CapExpectations(unittest.TestCase):
    def test_all_integer_caps(self):
        with (ROOT / "budgets.tsv").open(newline="") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        for game, weights in zip(GAMES, WEIGHTS, strict=True):
            item = (game["batch"], game["model"])
            costs = [independent_costs(s["curve"], game["roots"]) for s in game["support"]]
            value = Q(game["value"])
            check_ratio(self, game, costs, weights, value, 1)
            d = sum(weights)
            for row in rows:
                if (row["batch"], row["model"]) != item:
                    continue
                n = 1 << int(row["budget"])
                boundaries = list(accumulate(weights, initial=0))
                for method in ("mod", "floor"):
                    counts = []
                    for a, b in zip(boundaries, boundaries[1:]):
                        if method == "mod":
                            count = n//d * (b-a) + max(0, min(b, n%d) - a)
                        else:
                            count = int(Q(n*b, d)) - int(Q(n*a, d))
                        counts.append(count)
                    excess = Q(row[method+"_excess_low"])
                    self.assertEqual(excess, Q(row[method+"_excess_high"]))
                    self.assertEqual(sum(counts), n)
                    check_ratio(self, game, costs, counts, value+excess, int(row[method+"_witness"]))


class Draws(unittest.TestCase):
    def test_prefix_trees(self):
        for weights in WEIGHTS + EXTRA:
            for sampler in (Tree, Interval):
                prefix_counts(self, sampler, weights)

    def test_interval_and_truncation(self):
        for w in WEIGHTS + EXTRA:
            d = sum(w)
            n = 256
            mod = Counter()
            floor = Counter()
            for j in range(n):
                a = index(w, (j*d)//n)
                b = index(w, ((j+1)*d-1)//n)
                tape = f"{j:08b}"
                state = Interval(w)
                feed(state, tape)
                self.assertEqual(state.choice, a if a == b else None)
                mod[index(w, j % d)] += 1
                floor[b] += 1
            for seen, flag in ((mod, True), (floor, False)):
                self.assertEqual([seen[i] for i in range(len(w))], analyze.forced(w, 8, flag))

    def test_slot_boundaries(self):
        for w in WEIGHTS + EXTRA:
            d = sum(w)
            n = (d - 1).bit_length()
            for i, (mass, end) in enumerate(zip(w, accumulate(w), strict=True)):
                for j in (end-mass, end-1):
                    self.assertEqual(slot(w, j), i)
                    state = Rejection(w)
                    bits = f"{j:0{n}b}" if n else ""
                    prefix = "1" * (9*n) if 2**n > d else ""
                    self.assertEqual(feed(state, prefix + bits + "101"), len(prefix + bits))
                    self.assertEqual(state.choice, i)

    def test_small_rejections(self):
        for weights in EXTRA:
            counts = Counter()
            for j in range(1024):
                s = Rejection(weights)
                feed(s, f"{j:010b}")
                counts[s.choice] += 1
            pending = counts[None]
            self.assertEqual(Q(pending, 1024), analyze.rejection_pending(sum(weights), 10))
            for i, w in enumerate(weights):
                self.assertEqual(Q(counts[i], 1024-pending), Q(w, sum(weights)))

    def test_exact_boundary(self):
        # A dyadic tie is assigned by the half-open prefix convention.
        for tape, expected in (("01111", 0), ("10000", 1)):
            state = Interval((1, 1))
            self.assertEqual(feed(state, tape), 1)
            self.assertEqual(state.choice, expected)
        for c in list(accumulate(HARD))[:-1]:
            d = sum(HARD)
            k = 4096
            hit, rem = divmod(c << k, d)
            bits = format(hit, f"0{k}b")
            state = Interval(HARD)
            self.assertEqual(feed(state, bits), k)
            self.assertEqual(state.edges, [rem])
            self.assertIsNone(state.choice)
            # A continuation on the other side of the next half split resolves immediately.
            state.step(int(2*rem < d))
            self.assertIsNotNone(state.choice)

    def test_long_unresolved_tapes(self):
        for sampler in (Tree, Rejection):
            state = sampler(HARD)
            self.assertEqual(feed(state, "1"*4096), 4096)
            self.assertIsNone(state.choice)
            feed(state, "0"*256)
            self.assertIsNotNone(state.choice)
        same = Interval(HARD)
        self.assertEqual(feed(same, "1"), 1)
        self.assertEqual(feed(same, "01100"), 2)
        self.assertEqual(same.choice, 2)

    def test_invalid(self):
        for sampler in ALGORITHMS.values():
            for bad in ([], [0, 1], [-1, 2], [True], [0.5, 0.5]):
                with self.assertRaises(ValueError):
                    sampler(bad)
            for bit in (-1, True, 2, "1"):
                with self.assertRaises(ValueError):
                    sampler(HARD).step(bit)
            with self.assertRaises(ValueError):
                feed(sampler(HARD), "0?1")
        for outside in (-1, sum(HARD), True):
            with self.assertRaises(ValueError):
                slot(HARD, outside)


if __name__ == "__main__":
    unittest.main()
