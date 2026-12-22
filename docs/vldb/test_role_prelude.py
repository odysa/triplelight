"""Exercise deferred conversion without any access to the graph oracle."""

from copy import deepcopy
from itertools import permutations
import json
from unittest import TestCase

from . import role_finger as finger, role_prelude as gate
from .role_prices import digest


def marker(width, current, prior):
    bits = width.bit_length()
    assert 1 + 2*bits < width and 0 <= prior <= current <= width
    return 0, (1 << (width-1)) | (current << 1) | (prior << (bits+1))


def read(width, state):
    reached, flags = state
    if reached or flags & 1 or not (flags >> (width-1)):
        return None
    bits = width.bit_length()
    return flags >> 1 & finger.low(bits), flags >> (bits+1) & finger.low(bits)


def recover(order, current, prior):
    s = sum(1 << i for i in order[:current])
    earlier = sum(1 << i for i in order[:prior])
    p = 0 if current == prior else order[current-1]+1
    return s, (s ^ earlier) | (finger.low(p) & ~s)


def deliver(keys, old, value):
    hit, next_pos, path = finger.probe(keys, finger.candidates(len(keys), old), value)
    return hit, path, finger.apply(len(keys), old, next_pos, hit)


class Activation(TestCase):
    def test_encoding_cannot_conflict_with_active_ranks(self):
        for width in (16, 32, 64, 128):
            for n in range(width+1):
                self.assertIsNone(read(width, (0, finger.low(n))))
                for earlier in range(n+1):
                    pair = marker(width, n, earlier)
                    self.assertLess(pair[1], 1 << width)
                    self.assertEqual(read(width, pair), (n, earlier))
                    self.assertIsNone(read(width, (1, pair[1])))

    def test_restore_every_small_legal_prefix(self):
        for n in range(5):
            keys = [10+10*i for i in range(n)]
            for order in permutations(range(n)):
                for current in range(n+1):
                    for prior in range(current+1):
                        tail = order[prior:current]
                        if list(tail) != sorted(tail):
                            continue
                        state = 0, 0
                        for i, rank in enumerate(order[:current]):
                            hit, path, state = deliver(keys, state, keys[rank])
                            self.assertEqual(hit, rank)
                            self.assertGreaterEqual(len(path), 1)
                            if i < prior:
                                state = finger.end(state)
                        bits = read(16, marker(16, current, prior))
                        self.assertEqual(recover(order, *bits), state)
                        # A nonleader may cross pending literals without changing p.
                        last = keys[order[current-1]] if tail else -1
                        for x in (last+1, last+100):
                            for i, rank in enumerate(order):
                                y = keys[rank]+1
                                want = i < prior or (i < current and x >= y)
                                self.assertEqual(finger.direct(state, rank, y, x), want)
                        for x in (last+3, *(k for k in keys if k > last), 1000):
                            hit, path, after = deliver(keys, state, x)
                            if current == n:
                                self.assertEqual(path, [])
                            elif x == keys[order[current]]:
                                self.assertEqual(hit, order[current])
                                self.assertEqual(after, recover(order, current+1, prior))
                                self.assertTrue(path)
                            else:
                                # Cache exactly the encounter comparison at the first miss.
                                paid = 1 + sum(rank != order[current] for rank in path)
                                self.assertIn(paid - len(path), (0, 1))

    def test_miss_that_needs_one_extra_comparison(self):
        # The first encountered owner is the greatest. A key below the minimum
        # would take just one ordered comparison.
        order = 2, 1, 0
        _, path, _ = deliver([2, 4, 6], recover(order, 0, 0), 1)
        self.assertEqual(path, [0])
        self.assertNotIn(order[0], path)

    def test_extra_status_cannot_hide_after_first(self):
        packet = json.loads(gate.PACKET.read_bytes())
        corrupt = deepcopy(packet)
        rows = corrupt["panels"]["role-compact"]
        row = rows[0].split()
        row[3+gate.FIELDS.index("extra")] = "2"
        rows[0] = " ".join(row)
        with self.assertRaises(ValueError):
            gate.verify(corrupt)

    def test_retirement_and_setup_prices(self):
        raw = gate.PACKET.read_bytes()
        self.assertEqual(digest(raw), "2c0a418125b1eb7eed12bfffc4cca5db7f3520d1bfc4eaf02646afa09e6f36d2")
        totals = gate.verify(json.loads(raw))
        early, final = totals["first_panels"], totals["panels"]
        self.assertEqual((early["empty"], early["remapped"]), (624, 48))
        self.assertEqual((final["empty"], final["remapped"]), (0, 816))
        self.assertEqual((early["budget_linear_equal"], final["budget_linear_less"]), (624, 1248))
        self.assertEqual(totals["extras"]["binary_eager_more"], 40)
