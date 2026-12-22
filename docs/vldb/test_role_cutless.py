from itertools import product
from random import Random
from unittest import TestCase

from . import role_cutless as direct, role_cutless_verify as replay
from .role_cutless_count import count


class SavedClock(TestCase):
    def test_both_observations(self):
        self.assertEqual(replay.exhaustive(), dict(orders=292, truth=19536, instrumented=30397))

    def test_different_marker_observations(self):
        owners = ((1, 3), (2, 2, 7))
        plain = direct.Register(owners, False)
        metered = direct.Register(owners, True)
        recent = direct.PRIOR, 1
        old = direct.PRIOR, direct.PRIOR
        self.assertEqual(plain.emit(recent, 7, False)[0], old)
        self.assertEqual(metered.emit(recent, 7, False)[0], (direct.PRIOR, 2))
        self.assertEqual(metered.answers((direct.PRIOR, 2)),
                         ((True, False), (True, True), (True, True)))
        self.assertEqual(metered.emit((direct.PRIOR, 2), None)[0], old)
        self.assertEqual(metered.answers(old), plain.answers(old))

    def test_alias_keeps_the_pending_probe(self):
        groups = ((100, 350), (200, 200), (300, 300), (400, 400))
        for flag in (False, True):
            code = direct.Register(groups, flag)
            state, _ = code.emit(code.empty, 100)
            state, _ = code.emit(state, 350, False)
            restored = code.unrank(code.rank(state))
            self.assertEqual(code.answers(restored)[0], (True, flag))
            self.assertEqual(code.emit(restored, 375)[1], [1, 3, 2])
            reset, _ = code.emit(restored, None)
            self.assertEqual(code.emit(reset, 200)[1], [1])

    def test_mixed_alias_patterns(self):
        rows = []
        for i in range(3):
            a, z, w = 4*(i+1), 4*(i+4), 4*(i+7)
            rows.append(((a, a), (a, z), (a, a, w), (a, z, w)))
        for groups in product(*rows):
            for flag in (False, True):
                with self.subTest(groups=groups, flag=flag):
                    states = replay.verify(groups, flag)
                    self.assertEqual(states, count(groups, flag))
                    self.assertLessEqual(states, direct.maximum(3, flag))

    def test_random_large_alphabets(self):
        rng = Random(15)
        for m in (1, 8, 16, 17, 31, 32, 63, 64, 127, 128, 131):
            items = [3*i for i in range(3*m)]
            rng.shuffle(items)
            groups = sorted(tuple(sorted(items[i:i+3])) for i in range(0, 3*m, 3))
            for flag in (False, True):
                register = direct.Register(groups, flag)
                self.assertEqual(count(groups, flag), register.states)
                self.assertLessEqual(register.states, direct.maximum(m, flag))
                for value in (0, register.states-1, *(rng.randrange(register.states) for _ in range(8))):
                    self.assertEqual(register.rank(register.unrank(value)), value)

    def test_equality_at_all_widths(self):
        for m, expected in ((0, (0, 0)), (16, (29, 30)), (32, (56, 57)),
                            (64, (107, 108)), (128, (210, 211))):
            groups = [(i, i+m, i+2*m) for i in range(m)]
            for flag, width in enumerate(expected):
                states = count(groups, bool(flag))
                self.assertEqual(states, direct.maximum(m, bool(flag)))
                self.assertEqual((states-1).bit_length(), width)

    def test_reject_invalid_labels_and_codes(self):
        for groups in ([(0,)], [(0, 0, 1, 2)], [(2, 1)], [(2, 3), (3, 3)],
                       [(1, 2, 2)], [(4, 5), (1, 2)]):
            for method in (count, direct.Register):
                with self.assertRaises(ValueError):
                    method(groups, False)
        register = direct.Register([(1, 1)], False)
        for bit in (-1, register.states):
            with self.assertRaises(ValueError):
                register.unrank(bit)
