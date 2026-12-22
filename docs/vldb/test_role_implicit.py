"""Independently expand each owner alphabet at dispatch boundaries and both u64 lanes."""

from itertools import product
import json
from random import Random
from unittest import TestCase

from . import role_finger as finger, role_implicit as price


def cut(length, first):
    return sum(1 << j for j in range(64) if first+j < length)


def unpack(words, m):
    return {j for j in range(m) if words[j//64] >> (j % 64) & 1}


class Implicit(TestCase):
    def test_shape_including_the_absent_owner(self):
        for n, size in ((0, 16), (16, 16), (17, 16), (32, 16), (33, 24),
                        (64, 24), (65, 40), (128, 40), (129, 16)):
            self.assertEqual(price.header(n), size)
        for m in (32, 64, 128):
            axes = {("Group", d): (m+d, list(range(m))) for d in (0, 1)}
            width = price.small.owners(axes, "Cells")
            self.assertEqual(width, m+1)
            self.assertNotEqual(price.header(m), price.header(width))

    def test_selection_growth_can_dominate(self):
        trial = {"capacity": 128, "growth": 1024, "occupied": 80}
        rows = [(48, 128, 16, 112), (64, 176, 56, 160)]
        now, regular, compact = price.controls(64, trial, rows)
        self.assertEqual(now, (64, 24, 24, 1024, 184, 1024))
        self.assertEqual(regular, compact)
        self.assertEqual(regular[4:], (232, 1024))
        self.assertEqual(price.controls(129, trial, rows)[0], (129, 16, 16, 1024, 176, 1024))
        self.assertEqual(price.controls(128, trial, [])[0], (128, 40, 0, 1024, 80, 1024))

    def test_entire_small_alphabet(self):
        for m in range(7):
            a = set(range(m))
            for labels in product(range(4), repeat=m):
                # Previous hit, new hit, skipped unseen, possible unseen.
                prior, recent, skipped, possible = [
                    {i for i, label in enumerate(labels) if label == v} for v in range(4)]
                if max(recent | skipped, default=-1) >= min(possible, default=m):
                    continue
                state = tuple(sum(1 << j for j in selected)
                              for selected in (prior | recent, recent | skipped))
                expected = set(a - prior - recent - skipped)
                self.assertEqual(unpack([finger.candidates(m, state)], m), expected)
                for i in a:
                    for literal in (70, 71):
                        self.assertEqual(finger.direct(state, i, literal, 70),
                                         i in prior or i in recent and literal == 70)
                self.assertEqual(finger.end(state), (state[0], 0))

    def test_simulated_lanes_at_every_cut(self):
        rng = Random(1704)
        for m in (0, 1, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128):
            keys = [6*i for i in range(m)]
            oracle = (0, 0)
            seen = [0, 0]
            for _ in range(4):
                flags = [0, 0]
                oracle = finger.end(oracle)
                for i in range(m+1):
                    x = 6*i - (1 if rng.getrandbits(1) else 0)
                    live = [cut(m, 64*k) & ~(seen[k] | flags[k]) for k in (0, 1)]
                    expected = finger.candidates(m, oracle)
                    self.assertEqual(live[0] | live[1] << 64, expected)
                    issued, position, _ = finger.probe(keys, expected, x)
                    oracle = finger.apply(m, oracle, position, issued)
                    for k in (0, 1):
                        flags[k] = (flags[k] & seen[k]) | cut(position, 64*k) & ~seen[k]
                    if issued is not None:
                        seen[issued//64] |= 1 << (issued % 64)
                    self.assertEqual(tuple(w[0] | (w[1] << 64) for w in (seen, flags)), oracle)

    def test_same_probe_after_alias(self):
        keys = [100, 200, 300, 400]
        state = finger.apply(4, (0, 0), 1, 0)
        self.assertFalse(finger.direct(state, 0, 350, 100))
        self.assertTrue(finger.direct(state, 0, 350, 350))
        self.assertEqual(finger.probe(keys, finger.candidates(4, state), 375)[2], [1, 3, 2])

    def test_forecast_totals(self):
        rows = json.loads(price.PACKET.read_bytes())
        groups = price.verify()
        self.assertEqual(sum(len(price.decode(v)) for v in rows["panels"].values()), 1248)
        self.assertEqual(groups["panels"]["small_capacity_lower"], 0)
        self.assertEqual(groups["extras"]["small_capacity_lower"], 192)
        self.assertEqual(groups["extras"]["capacity_above_map"], 24)
