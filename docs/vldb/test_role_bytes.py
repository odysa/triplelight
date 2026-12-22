"""Adversarial cases for the packed monotone lane observer."""

from bisect import bisect_left, bisect_right
from random import Random
from unittest import TestCase

from . import role_bytes as lanes

U64 = (1 << 64) - 1
ONES = ((1 << 128) - 1) // 255
HI = 128 * ONES


def build(keys):
    # Directly find the least sufficient power of two.
    width = 1
    while (keys[-1] - keys[0]) // width >= 126:
        width *= 2
    low = max(0, keys[0] - width)

    def digit(x):
        return min(127, max(0, x - low) // width)

    table = [digit(x) for x in keys] + [127] * (16 - len(keys))
    return table, digit


def counts(table, x):
    encoded = sum(c << (8 * i) for i, c in enumerate(table))
    assert (encoded | HI) >= x * ONES and ((x * ONES) | HI) >= encoded
    lt = 16 - (((encoded | HI) - x * ONES) & HI).bit_count()
    le = ((((x * ONES) | HI) - encoded) & HI).bit_count()
    return lt, le


class Lanes(TestCase):
    def test_guards(self):
        for width in range(1, 17):
            for x in range(128):
                table = [x] * width + [127] * (16 - width)
                for target in (0, max(0, x - 1), x, min(x + 1, 127), 127):
                    self.assertEqual(
                        counts(table, target), (bisect_left(table, target), bisect_right(table, target))
                    )

    def test_old_right_edge_and_one_alias(self):
        rng = Random(1238)
        collections = [[0], [U64], [0, 1, U64 - 1, U64], list(range(16)), list(range(U64 - 15, U64 + 1))]
        for width in range(2, 17):
            collections.extend(sorted({rng.getrandbits(64) for _ in range(width)}) for _ in range(24))
        for keys in collections:
            table, digit = build(keys)
            self.assertLess(max(table[: len(keys)]), 127)
            targets = [0, U64, *keys, *[rng.getrandbits(64) for _ in range(8)]]
            for x in targets:
                lt, le = counts(table, digit(x))
                for active in (1, (1 << len(keys)) - 1, rng.randrange(1, 1 << len(keys))):
                    equal = active & ((1 << le) - (1 << lt))
                    if not equal:
                        cut = min(len(keys), le)
                        found = None
                    elif equal.bit_count() == 1:
                        i = equal.bit_length() - 1
                        cut = i + int(keys[i] <= x)
                        found = i if keys[i] == x else None
                    else:
                        continue
                    true = bisect_right(keys, x)
                    exact = next((i for i, v in enumerate(keys) if v == x and active >> i & 1), None)
                    self.assertEqual(found, exact)
                    self.assertEqual(active >> cut << cut, active >> true << true)

    def test_ambiguous_clump(self):
        table, digit = build([0, 1, 2, 3, U64])
        a, b = counts(table, digit(2))
        self.assertEqual((a, b), (0, 4))
        # A dynamic mask can leave an inactive equality with just one false candidate.
        self.assertEqual(0b10010 & ((1 << b) - (1 << a)), 2)

    def test_forbidden_classification(self):
        for invalid in ("0 1 0 1 1 0 0 0 1", "0 1 0 1 1 0 0 11 1", "0 1 0 1 1 0 0 65 1"):
            with self.assertRaises(ValueError):
                list(lanes.outcomes(invalid))
