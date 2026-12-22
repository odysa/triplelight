"""Validate singleton outcomes independently of the worker and the packed replay."""

from random import Random
from unittest import TestCase

from . import role_residue as model
from .test_role_bytes import build, U64


class ExtraBits(TestCase):
    def test_ranges(self):
        rng = Random(443)
        for s in range(59):
            span = 125 if not s else 126 << (s - 1)
            for a in (0, U64 - span, rng.randrange(U64 - span + 1)):
                keys = sorted({a, a + span, *[a + rng.randrange(span + 1) for _ in range(11)]})
                _, coarse = build(keys)
                origin = max(0, a - (1 << s))
                age = max(0, s - 3)

                def residue(x):
                    return (max(x - origin, 0) >> age) & 7

                word = (s << 48) + sum(residue(k) << (i * 3) for i, k in enumerate(keys))
                self.assertLess(word, 1 << 54)
                self.assertEqual(word >> 48, s)
                for i, k in enumerate(keys):
                    extra = (word >> (3 * i)) & 7
                    for x in (k, 0, U64, max(0, k - 1), min(U64, k + 1), k ^ (1 << rng.randrange(64))):
                        if coarse(x) != coarse(k):
                            continue
                        self.assertGreaterEqual(x, origin)
                        self.assertLess(coarse(x), 127)
                        self.assertEqual(
                            ((x - origin) >> age),
                            coarse(x) * (1 << min(3, s)) + (residue(x) % (1 << min(3, s))),
                        )
                        if extra != residue(x):
                            self.assertEqual(extra < residue(x), k < x)
                        elif s <= 3:
                            self.assertEqual(k, x)

    def test_hit_and_miss(self):
        line = "0 1 0 1 1 0 0 27 9 0 1 0 1 1 0 0 28 4"
        self.assertEqual(list(model.parts(line, "5 0 0 4")), [("edge_miss", 5, 0, 4), ("edge_hit", 0, 4, 0)])
        for wrong in ("", "5 0 0", "5 1 0 4", "5 0 1 1", "5 0 0 5", "5 0 0 3 0"):
            with self.assertRaises(ValueError):
                list(model.parts(line, wrong))

    def test_conservation(self):
        prior = "0 1 0 1 1 0 0 27 9"
        raw = "0 1 0 1 1 0 0 91 5 0 1 0 1 1 0 0 219 4"
        self.assertEqual(model.combine(prior, raw), "5 0")
        for wrong in (raw[:-1] + "6", raw + " " + raw, raw.replace("91", "27")):
            with self.assertRaises(ValueError):
                model.combine(prior, wrong)
