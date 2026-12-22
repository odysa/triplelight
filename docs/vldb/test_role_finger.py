from itertools import product
from random import Random
import unittest

from . import role_finger as f


class Finger(unittest.TestCase):
    def test_all_small_views_and_witnesses(self):
        for m in range(8):
            words = set()
            for state in product(range(1 << m), repeat=2):
                reached, flags = state
                possible = f.candidates(m, state)
                if possible and flags >= (possible & -possible):
                    with self.assertRaises(ValueError):
                        f.encode(m, state)
                    continue
                number = f.encode(m, state)
                self.assertEqual(f.decode(m, number), state)
                self.assertEqual(f.replay(*f.witness(m, state)), state)
                words.add(number)
            self.assertEqual(words, set(range(f.states(m))))

    def test_issuing_bit_and_hidden_alias(self):
        keys = [100, 200, 300, 400]
        state = f.apply(4, (0, 0), 1, 0)
        self.assertEqual(state, (1, 1))
        # ID 350 is another member of owner 100. It certifies 350 by
        # advancing the literal cut. No minimum lookup occurred.
        self.assertFalse(f.direct(state, 0, 350, 100))
        self.assertTrue(f.direct(state, 0, 350, 350))
        self.assertTrue(f.direct(f.end(state), 0, 350, 0))
        self.assertFalse(f.direct(state, 1, 200, 350))
        self.assertEqual(f.probe(keys, f.candidates(4, state), 375)[2], [1, 3, 2])
        # Treating that alias as an additional minimum loses probes.
        self.assertEqual(f.probe(keys, 1 << 3, 375)[2], [3])
        self.assertEqual(f.end(state), (1, 0))

    def test_suspended_and_final_positions(self):
        rng = Random(17018)
        for m in (0, 1, 16, 17, 31, 32, 33, 39, 40, 63, 64, 65, 127, 128):
            keys = list(range(1, 2*m, 2))
            for _ in range(6):
                arrivals = [sorted(rng.sample(range(2*m+1), rng.randint(0, m)))
                            for _ in range(9)]
                word = f.replay(keys, arrivals)
                self.assertEqual(f.decode(m, f.encode(m, word)), word)
            self.assertEqual(f.replay(keys, [[2*m]]), (0, f.low(m)))
            self.assertEqual(f.replay(keys, [[2*m], keys]), (f.low(m), f.low(m)))
            self.assertEqual(f.replay(keys, [keys, []]), (f.low(m), 0))
            for code in (0, 3**m-1, f.states(m)-1):
                self.assertEqual(f.encode(m, f.decode(m, code)), code)
        self.assertLessEqual(f.states(39), 1 << 64)
        self.assertGreater(f.states(40), 1 << 64)

    def test_unrealizable_transitions(self):
        with self.assertRaises(ValueError):
            f.apply(2, (0, 1), 0, None)
        with self.assertRaises(ValueError):
            f.apply(2, (0, 0), 1, 1)
        with self.assertRaises(ValueError):
            f.apply(2, (0, 0), 3, None)
        with self.assertRaises(ValueError):
            f.apply(2, (0, 1), 2, 0)
        with self.assertRaises(ValueError):
            f.decode(3, f.states(3))
