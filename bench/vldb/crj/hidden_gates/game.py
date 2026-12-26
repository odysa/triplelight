"""Exact finite games. Random choices precede any cursor observation."""
from dataclasses import dataclass
from fractions import Fraction as F


@dataclass(frozen=True)
class Arena:
    delivery: int = 1
    cell: int = 1

    def __post_init__(self):
        if (any(type(x) is not int or x < 0 for x in (self.delivery, self.cell))
                or self.delivery + self.cell == 0):
            raise ValueError("expected nonnegative integer charges with at least one positive")

    def cost(self, events, cells):
        return self.delivery * events + self.cell * cells


@dataclass(frozen=True)
class Ratios:
    deterministic: F
    randomized: F
    reverse_probability: F


def ratios(family):
    a = F(family.reveal, family.cells)
    b = F((family.n + 1) * family.gate, 2 * family.short)
    worst = F(family.n * family.gate, family.short)
    return Ratios(1 + min(a, worst), 1 + a * b / (a + b), b / (a + b))


@dataclass(frozen=True)
class Capacity:
    offline: int
    online: int


def thresholds(family, arena):
    ordinary = arena.cost(family.n * family.forward, family.cells)
    short = arena.cost(family.short, family.short)
    extra = short - arena.cost(2 * family.n, 2 * family.n)
    return Capacity(max(ordinary, short), ordinary + max(0, extra))


@dataclass(frozen=True)
class Completion:
    success: F
    forward_probability: F
    ranks: int


def completion(family, arena, limit):
    if type(limit) is not int or limit < 0:
        raise ValueError("invalid arena limit")
    caps = thresholds(family, arena)
    if limit < caps.offline:
        return Completion(F(0), F(0), 0)
    if limit >= caps.online:
        return Completion(F(1), F(1), family.n)
    available = limit - arena.cost(family.short, family.short + family.common)
    k = max(0, available // arena.cost(family.gate, 6))
    z = F(family.n, 2 * family.n - k)
    return Completion(z, z, k)
