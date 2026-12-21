"""Capacity and routing for the finite one-bit mode bound.

The rank alphabet at level j numbers all residual words at one exact mode
and mask. Modes are cyclically balanced. Routing works directly on this
rank, independently of the residual tuple codec.
"""

from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from math import ceil, comb, factorial

from .directory_modal import Omission


def _bounded(alphabet, m, limit):
    """Evaluate the multinomial sum as a polynomial in unused symbol slots."""
    unused = alphabet * limit - m
    falling = [1]
    for i in range(min(limit, unused)):
        falling.append(falling[-1] * (limit - i))
    coeff = [1] + [0] * unused
    for _ in range(alphabet):
        coeff = [sum(falling[k] * coeff[d - k] for k in range(min(limit, d) + 1))
                 for d in range(unused + 1)]
    ways, residue = divmod(factorial(m) * coeff[unused], factorial(limit) ** alphabet)
    if residue:
        raise ArithmeticError("nonintegral histogram count")
    return ways


@dataclass(frozen=True)
class Levels:
    c: int
    t: int

    def __post_init__(self):
        if self.c < 3 or self.t < self.c:
            raise ValueError("at least three ranks and t >= c required")

    @property
    def m(self):
        return self.c * (self.t - 1) + 1

    @cached_property
    def loads(self):
        """Only levels that might overflow. Higher levels keep every ordinal."""
        loads = [0] * self.t
        masks = seen = 0
        for j in range(self.t, self.m + 1):
            through = _bounded(self.c, self.m, j)
            cells = self.c * comb(self.m, j)
            current, remainder = divmod(through - seen, cells)
            if remainder:
                raise ArithmeticError("asymmetric orbit")
            loads.append(current)
            masks += cells
            seen = through
            if j == self.m or masks * (self.c - 1) ** (self.m - j - 1) <= through:
                break
        return loads

    @cached_property
    def bottleneck(self):
        required = Fraction()
        masks = words = 0
        for j in range(self.t, len(self.loads)):
            count = comb(self.m, j)
            masks += count
            words += self.loads[j] * count
            required = max(required, Fraction(words, masks))
        return required

    def overflow(self, slots):
        """Reserve incoming ordinals, including any holes left by prior levels."""
        out = [0] * (len(self.loads) + 1)
        for j in range(len(self.loads) - 1, self.t - 1, -1):
            incoming = ((self.m - j) * out[j + 1] + j) // (j + 1)
            out[j] = max(0, self.loads[j] + incoming - slots)
        return out

    def place(self, mask, ordinal):
        slots, out = self.allocated
        j = mask.bit_count()
        while ordinal >= slots:
            if j <= self.t:
                raise ArithmeticError("insufficient slots")
            mask, position = Omission(self.m, j, out[j]).drop(mask, ordinal - slots)
            j -= 1
            ordinal = self.loads[j] + position
        return mask, ordinal

    def recover(self, mask, ordinal):
        slots, out = self.allocated
        j = mask.bit_count()
        while j < len(self.loads) and ordinal >= self.loads[j]:
            extra = Omission(self.m, j + 1, out[j + 1])
            mask, position = extra.restore(mask, ordinal - self.loads[j])
            j += 1
            ordinal = slots + position
        return mask, ordinal

    @cached_property
    def allocated(self):
        minimum = ceil(self.bottleneck)
        for slots in (minimum, minimum + 1):
            out = self.overflow(slots)
            if not out[self.t]:
                return slots, out
        raise ArithmeticError("one additional slot must suffice")
