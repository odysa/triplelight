"""Exact fixed-width ternary mode blocks with at least t one-bit queries.

The two-bit state precedes a payload of m mask bits and a fixed-width
enumerative suffix. Only the trusted images returned by encode are inputs to
decode. The parameter t, hence m and all offsets, is public.
"""

from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from math import ceil, comb


def frequencies(m, hits):
    """Number of cyclic successors among all positions outside the mode."""
    rest = m - hits
    return range(max(0, rest - hits + 1), min(rest, hits) + 1)


def load(m, hits):
    return sum(comb(m - hits, count) for count in frequencies(m, hits))


def _rank(bits, hits):
    """Group bit vectors by population and order each group by colex rank."""
    n = len(bits)
    weight = sum(bits)
    ordinal = sum(comb(n, i) for i in frequencies(n + hits, hits) if i < weight)
    used = 0
    for i, present in enumerate(bits):
        if present:
            used += 1
            ordinal += comb(i, used)
    return ordinal


def _unrank(n, hits, ordinal):
    for weight in frequencies(n + hits, hits):
        size = comb(n, weight)
        if ordinal < size:
            break
        ordinal -= size
    else:
        raise ValueError("suffix exceeds mode capacity")
    bits = [0] * n
    for i in reversed(range(n)):
        if not weight:
            break
        before = comb(i, weight)
        if before <= ordinal:
            bits[i] = 1
            weight -= 1
            ordinal -= before
    return bits


def _positions(mask):
    """Yield increasing zero-based positions of set bits."""
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def _bucket(index, total, parts):
    """Invert floor(j * total / parts) boundaries, including empty buckets."""
    j = ((index + 1) * parts - 1) // total
    return j, index - j * total // parts


@dataclass(frozen=True)
class Omission:
    """Distribute equal loads from p-element masks to their immediate subsets."""

    m: int
    p: int
    extra: int

    def drop(self, mask, offset):
        p, q, extra = self.p, self.m + 1 - self.p, self.extra
        label, inside = _bucket(offset, extra, p)
        ones = list(_positions(mask))
        dropped = ones[(label + sum(ones)) % p]
        lower = mask ^ (1 << dropped)
        start = (1 - q - sum(ones) + dropped) % p
        after = self.m - 1 - dropped - (lower >> (dropped + 1)).bit_count()
        base = (start + after) * extra // p - start * extra // p
        return lower, base + inside

    def restore(self, mask, offset):
        p, q, extra = self.p, self.m + 1 - self.p, self.extra
        start = (1 - q - sum(_positions(mask))) % p
        label, inside = _bucket(offset + start * extra // p, extra, p)
        zeros = list(_positions(((1 << self.m) - 1) ^ mask))
        dropped = zeros[q - 1 - (label - start)]
        return mask | (1 << dropped), (label % p) * extra // p + inside


@dataclass(frozen=True)
class Ternary:
    """A code using the least possible payload at three directory states."""

    t: int

    def __post_init__(self):
        if self.t < 3:
            raise ValueError("at least three guaranteed hits required")

    @property
    def m(self):
        return 3 * self.t - 2

    @cached_property
    def bottleneck(self):
        """Minimum number of suffix slots per state-mask pair, before rounding."""
        low = load(self.m, self.t)
        high = load(self.m, self.t + 1)
        p, q = self.t + 1, self.m - self.t
        return max(Fraction(low), Fraction(p * low + q * high, p + q))

    @cached_property
    def width(self):
        return (ceil(self.bottleneck) - 1).bit_length()

    @cached_property
    def _excess(self):
        return max(0, load(self.m, self.t + 1) - (1 << self.width))

    def _pack(self, mode, mask, rank):
        limit = 1 << self.width
        if rank >= limit:
            if mask.bit_count() != self.t + 1:
                raise ArithmeticError("only the next level can exceed capacity")
            route = Omission(self.m, self.t + 1, self._excess)
            mask, offset = route.drop(mask, rank - limit)
            rank = load(self.m, self.t) + offset
        if not 0 <= rank < limit:
            raise ArithmeticError("lower level exhausted")
        return ((mode * limit + rank) << self.m) | mask

    def _unpack(self, image):
        mode, rank = divmod(image >> self.m, 1 << self.width)
        mask = image & ((1 << self.m) - 1)
        if mask.bit_count() == self.t and rank >= load(self.m, self.t):
            route = Omission(self.m, self.t + 1, self._excess)
            mask, offset = route.restore(mask, rank - load(self.m, self.t))
            rank = (1 << self.width) + offset
        return mode, mask, rank

    def encode(self, values):
        if len(values) != self.m or any(x not in (0, 1, 2) for x in values):
            raise ValueError("a ternary word of the public length is required")
        counts = [values.count(mode) for mode in range(3)]
        mode = next(i for i in range(3) if counts[i] >= counts[(i + 1) % 3]
                    and counts[i] > counts[(i + 2) % 3])
        mask = sum(1 << j for j, value in enumerate(values) if value == mode)
        bits = [int(value == (mode + 1) % 3) for value in values if value != mode]
        return self._pack(mode, mask, _rank(bits, counts[mode]))

    def decode(self, image):
        mode, mask, rank = self._unpack(image)
        hits = mask.bit_count()
        bits = iter(_unrank(self.m - hits, hits, rank))
        return tuple(mode if mask & (1 << j) else (mode + 2 - next(bits)) % 3
                     for j in range(self.m))

    def lookup(self, image, position):
        """Return the exact answer and whether only one payload bit was needed."""
        if not 0 <= position < self.m:
            raise IndexError(position)
        if (image >> position) & 1:
            return image >> (self.m + self.width), True
        return self.decode(image)[position], False
