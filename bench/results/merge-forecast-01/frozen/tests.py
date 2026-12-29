"""Small arithmetic checks and in-memory scoring fixtures. No engine, graph or live counters."""
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import forecast as f
import score as s


class Model(unittest.TestCase):
    def test_rank(self):
        for n in (1, 9, 10, 11, 101, 1432, 11000):
            keys = sorted(range(n), key=lambda x: str(x)+">")
            self.assertEqual([f.rank(k, n) for k in keys], list(range(n)))

    def test_boundaries(self):
        self.assertEqual(list(f.bounds(3, 255)), [0])
        self.assertEqual(list(f.bounds(255, 256)), [0, 1])
        self.assertEqual(list(f.cursor([255]*1025)), [0, 1, 0, 1])
        self.assertEqual(list(f.batches(0, 4094, 10000)), list(range(16)))
        self.assertEqual(list(f.batches(0, 4095, 10000)), list(range(32)))
        self.assertEqual(list(f.batches(1, 4096, 4098)), [*range(17), 16])
        self.assertEqual(list(f.batches(0, 4095, 4096)), list(range(16)))
        self.assertEqual([f.capacity(mib) for mib in f.CAPS], [170, 341, 512])

    def test_second_chance(self):
        # Different shards do not contend. A just-referenced old key survives.
        c = f.Clock(3)
        for b in (0, 16, 32, 1, 48, 16, 64):
            c.visit(b)
        self.assertEqual(c.snapshot(), (1, 6, 6, 2))
        self.assertEqual(c.flags, {1: True, 16: False, 48: True, 64: True})
        # If both frames are referenced, the hand makes a full revolution,
        # and evicts the first frame even if it was hit most recently.
        c = f.Clock(2)
        for b in (0, 16, 1, 32, 16, 48):
            c.visit(b)
        self.assertEqual(c.flags, {1: True, 32: False, 48: True})
        # Exhaust tiny one-shard words against circular overwrite with a moving index.
        for seq in product(range(3), repeat=6):
            c = f.Clock(2)
            slots, ref, hand, misses = [None]*2, [0, 0], 0, 0
            for i, key in enumerate(seq):
                c.visit(key*16)
                if key in slots:
                    ref[slots.index(key)] = 1
                else:
                    misses += 1
                    while ref[hand]:
                        ref[hand] = 0
                        hand = 1-hand
                    slots[hand], ref[hand] = key, 1
                    hand = 1-hand
                self.assertEqual(c.snapshot(), (i+1-misses, misses, misses, max(0, misses-2)))

    def test_memo(self):
        entries = []
        for k in range(8):
            self.assertFalse(f.memo_hit(entries, k))
        self.assertTrue(f.memo_hit(entries, 4))
        self.assertEqual(entries, [4, 6, 5, 7, 3, 2, 1, 0])
        self.assertFalse(f.memo_hit(entries, 8))
        self.assertEqual(entries, [8, 4, 6, 5, 7, 3, 2, 1])


def synthetic(change=0):
    rows = []
    for phase in s.PHASES:
        for (cap, panel, role, metric), values in s.frozen().items():
            if metric == "pso_hits":
                rows.append([cap, phase, panel, role, "pso_bytes", *([0]*11)])
            altered = cap == "128" and panel == "fresh" and role == "target" and metric == "pso_hits"
            arms = list(values[:4])
            if phase == "before" and altered:
                arms[3] += change
            rows.append([cap, phase, panel, role, metric, *arms, *f.contrasts(arms),
                         int(altered and change != 0)])
    return rows


class Scoring(unittest.TestCase):
    def test_direction(self):
        exact = s.score(f.table(s.HEADER, synthetic()))
        self.assertEqual(exact["n_errors"], 0)
        self.assertEqual(exact["stats"]["pso_hits_raw_arm"]["cells"], 288)
        changed = s.score(f.table(s.HEADER, synthetic(3)))
        self.assertEqual(changed["n_errors"], 4)
        self.assertEqual(changed["stats"]["pso_hits_raw_arm"]["max_abs"], 3)

    def test_single(self):
        rows = [(*r[1:5], r[0], *r[5:9]) for r in synthetic()
                if r[0] == "256" and r[3] != "prior_target"]
        data = f.table(s.DIAGNOSTIC, rows)
        exact = s.score(data, 256)
        self.assertEqual(exact["n_errors"], 0)
        self.assertEqual(exact["stats"]["pso_hits_raw_arm"]["cells"], 96)
        with self.assertRaises(ValueError):
            s.score(data, 384)
        with self.assertRaises(ValueError):
            s.score(data)

    def test_corruption(self):
        rows = synthetic()
        with self.assertRaises(ValueError):
            s.score(f.table(s.HEADER, rows[:-1]))
        with self.assertRaises(ValueError):
            s.score(f.table(s.HEADER, rows[:-1]+[rows[0]]))
        for pos, value in ((0, 512), (1, "x"), (5, -1), (9, 5), (-1, 1)):
            bad = [rows[0].copy(), *rows[1:]]
            bad[0][pos] = value
            with self.assertRaises(ValueError):
                s.score(f.table(s.HEADER, bad))
        sums = next(r for r in rows if r[3:5] == ["prior_target", "pso_bytes"])
        sums[5:9] = [1]*4
        with self.assertRaises(ValueError):
            s.score(f.table(s.HEADER, rows))


if __name__ == "__main__":
    unittest.main()
