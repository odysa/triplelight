"""Check conservative full-frame joins with explicit unknown donor splits and reset choices."""
from itertools import product
from random import Random
import unittest

from run_calls import HIGH, LOW, STEP, Lattice, audit
from test_carry_cuts import packed
from test_wd_carry import keys, requests


def exact_pair(sums):
    """Enumerate the first donor length and forward-check each possible continuation."""
    paths = []
    for initial in range(LOW, HIGH+1, STEP):
        p = [initial]
        for width in sums:
            v = width-p[-1]
            if not LOW <= v <= HIGH or (v-LOW) % STEP:
                break
            p.append(v)
        else:
            paths.append(p)
    return paths


def brute(widths, split, prefix, cap, k, limit):
    """All descriptor subsets and both starts when each key needs at most two inline reads."""
    n = len(widths)
    ordered = keys([1+prefix]+[1]*(n-1), [1]*(n-1))
    candidates = [(0, 1) if i or not prefix else (0,) for i in range(n)]
    best_calls = best_both = 0
    for chosen in product(*candidates):
        charged = True
        for clipped in (False, True):
            tail = None
            calls = True
            for ranks in ordered:
                served = ranks[int(clipped and ranks[0] == tail):]
                tail = ranks[-1]
                before = requests(tuple(widths[i] for i in served), cap)
                if before > 2:
                    raise ValueError("outside enumerated domain")
                selected = [i for i in served if chosen[i]]
                if not selected:
                    continue
                # A nonempty key needs a primary read. At most one donor read can remain.
                first, last = selected[0], selected[-1]
                savings = sum(widths[i]-22 for i in selected)
                union = sum(split[first:last+2])
                calls &= (len(selected) == last-first+1 <= k and
                          (len(selected) == 1 or union <= limit) and before == 2
                          and sum(widths[i] for i in served)-savings <= cap)
                charged &= union <= savings
            if not calls:
                break
        else:
            total = sum(x*(w-22) for x, w in zip(chosen, widths, strict=True))
            best_calls = max(total, best_calls)
            if charged:
                best_both = max(total, best_both)
    return best_calls, best_both


class Batches(unittest.TestCase):
    def test_lattice(self):
        rng = Random(716487)
        for _ in range(1000):
            m = rng.randint(1, 16)
            known = [rng.randrange(LOW, HIGH+1, STEP) for _ in range(m+1)]
            sums = [x+y for x, y in zip(known, known[1:])]
            if rng.getrandbits(1):
                sums[rng.randrange(m)] += rng.choice((-12*STEP, 3*STEP, -STEP, 1))
            exact = exact_pair(sums)
            state = Lattice()
            self.assertEqual(bool(exact), all(state.prepend(w) for w in reversed(sums)))
            if exact:
                self.assertEqual((state.lo, state.hi), (exact[0][0], exact[-1][0]))
                self.assertEqual(state.fresh, min(map(sum, exact)))
                self.assertEqual(state.carried, min(sum(p[1:]) for p in exact))

    def test_single_call_oracle(self):
        gen = Random(5812)
        for _ in range(100):
            n = gen.randint(7, 9)
            widths = [gen.randrange(283, 412, 32) for _ in range(n)]
            prefix = gen.getrandbits(1)
            split = [gen.randrange(283, 412, 32) for _ in range(n+1)]
            costs = [x+y for x, y in zip(split, split[1:])]
            if prefix:
                costs[0] = 0
            words = packed([prefix+1]+[1]*(n-1), [1]*(n-1), widths, costs)
            cap, k, limit = 2200, 3, gen.randrange(900, 1750)
            solution = audit(words, n*256, cap, k, limit)
            opt = brute(widths, split, prefix, cap, k, limit)
            for tag, value in zip(("calls", "both"), opt, strict=True):
                self.assertGreaterEqual(solution[tag]["upper"], value)
            self.assertEqual(solution["stats"]["multiple"], 0)

    def test_unresolved_multiple_call(self):
        words = packed([1]*10, [1]*9, [411]*10, [566]*10)
        x = audit(words, 2560, 2020, 3)
        self.assertEqual(x["stats"]["multiple"], 1)
        self.assertEqual(x["calls"]["upper"], 2*3*389)

    def test_repayment_by_a_real_interval(self):
        lengths = [411]*8
        words = packed([1]*8, [1]*7, lengths, [566]*8)
        p = audit(words, 2048, 2200, 3)
        self.assertEqual(p["stats"]["multiple"], 0)
        self.assertEqual((p["calls"]["upper"], p["both"]["upper"]), (1167, 1167))
        self.assertEqual((p["single_calls"], p["single_both"]), (0, 0))
        self.assertEqual(audit(words, 2048, 2200, 3, 1131)["calls"]["upper"], 0)
        self.assertEqual(audit(words, 2048, 2200, 3, 1132)["calls"]["upper"], 1167)

    def test_invalid_primary_or_partial(self):
        words = packed([1]*8, [1]*7, [411]*8, [0]*5+[566]*3)
        with self.assertRaisesRegex(ValueError, "expansion"):
            audit(words, 2048, 2200, 4)
        self.assertEqual(audit(words, 2048, 2200, 3)["calls"]["upper"], 1167)
        self.assertEqual(audit(words, 2047, 2200, 3)["calls"]["upper"], 0)

    def test_public_v5(self):
        import frame_transfer
        from wd_holdout import ROOT
        from wd_cut_check import load
        original = load(ROOT/"sweep-controls.json")["synthetic-v5"]
        source = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
        words, _, _, journal = frame_transfer.load(source, original["rows"])
        self.assertEqual(journal, original["journal"])
        for cap in (262144, 249802):
            q = audit(words, original["rows"], cap)
            self.assertLessEqual(q["both"]["upper"], q["calls"]["upper"])
            if cap == 262144:
                self.assertEqual(q["single_calls"], 0)


if __name__ == "__main__":
    unittest.main()
