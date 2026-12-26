"""Deterministic prefixes and a checkable gap at a hard cap or unknown price."""
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache, partial

from ..postings.cut import minimum
from ..postings.model import Prices
from .switches import inventory, moves


@dataclass(frozen=True)
class Retention:
    """Hard limit on a fixed-width private delivery and shared cell arena."""

    limit: int
    delivery: int
    cell: int

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.limit, self.delivery, self.cell))
                or self.limit < 0 or self.delivery < 0 or self.cell <= 0):
            raise ValueError("expected integral limit, nonnegative delivery and positive cell charges")


@dataclass(frozen=True)
class Plan:
    lengths: dict
    events: int
    cells: int

    def price(self, a, b):
        return self.events * b + self.cells * a


@dataclass(frozen=True)
class Bound:
    plan: Plan
    score: Fraction | None
    lower: Fraction | None
    support: tuple[int, int, int]
    components: int = 0
    crossing: tuple[int, int] | None = None
    additive: Fraction = Fraction(0)
    factor: Fraction | None = None


def choose(streams, certificates, *, cap=None, blocked=frozenset()):
    """Bracket minimum deliveries at a hard retention cap, or approximate minimax.

    Both objectives return an interval with an actual feasible upper plan.
    An integer cap counts cells. A Retention cap can charge both pools.
    None returned denotes a proven infeasible cap. The zero-cost ratio is undefined.
    The support tuple is (cell price, event price, exact minimum).
    Optional blocked cells must be avoidable by at least one allocation.
    """
    return planner(streams, certificates, blocked)(cap)


def planner(streams, certificates, blocked):
    """Reuse recent scalar cuts for different caps on one immutable profile."""

    def recover(lengths):
        if any(not 0 <= n <= len(streams[r]) for r, n in lengths.items()):
            raise ArithmeticError("plan outside offered prefixes")
        for (s, t), cert in certificates.items():
            if not cert.decided(lengths["f", s], lengths["r", t]):
                raise ArithmeticError("plan does not certify all pairs")
        return Plan(lengths, sum(lengths.values()), len(inventory(streams, lengths)))

    @lru_cache(maxsize=8)
    def cut(a, b):
        prices = Prices(alpha=a, beta=b)
        if blocked:
            penalty = 1 + (a + b) * sum(map(len, streams.values()))
            prices = Prices(alpha=a, beta=b, price=lambda key: penalty if key in blocked else a)
        result = minimum(streams, certificates, prices)
        if blocked and result.cost >= penalty:
            raise ValueError("no plan avoids all blocked cells")
        plan = recover(result.lengths)
        if plan.price(a, b) != result.cost:
            raise ArithmeticError("scalar price disagrees with recovered plan")
        return plan

    return partial(_solve, streams, certificates, recover, cut)


def _solve(streams, certificates, recover, cut, cap):
    if cap is not None and not isinstance(cap, Retention):
        cap = Retention(cap, 0, 1)
    d, c = (0, 1) if cap is None else (cap.delivery, cap.cell)
    left, right = cut(0, 1), cut(c, d)
    e, u = left.events, right.cells
    if cap is not None and cap.limit < right.price(c, d):
        return None
    if not e:
        zero = None if cap is None else Fraction()
        return Bound(left, zero, zero, (0, 1, 0))

    def gap(events, cells):
        return events * u - cells * e if cap is None else cap.limit - d * events - c * cells

    def score(events, cells):
        if cap is None:
            return max(Fraction(events, e), Fraction(cells, u))
        return Fraction(events) if gap(events, cells) >= 0 else None

    # Find an exposed segment spanning the target. Early returns already
    # meet a one-resource lower bound or attain the supporting line.
    if gap(left.events, left.cells) >= 0 or right.events == e:
        best = left if gap(left.events, left.cells) >= 0 else right
        value = score(best.events, best.cells)
        return Bound(best, value, value, (0, 1, e))
    while True:
        slope = Fraction(right.events - left.events, left.price(c, d) - right.price(c, d))
        n, m = slope.numerator, slope.denominator
        a, b = c * n, m + d * n
        proposal = cut(a, b)
        optimum = proposal.price(a, b)
        support = a, b, optimum
        sign = gap(proposal.events, proposal.cells)
        if sign > 0 and proposal.events == e:
            value = score(proposal.events, proposal.cells)
            return Bound(proposal, value, value, (0, 1, e))
        if sign == 0:
            value = score(proposal.events, proposal.cells)
            return Bound(proposal, value, value, support)
        if optimum == left.price(a, b):
            break
        if sign < 0:
            left = proposal
        else:
            right = proposal

    lower = (Fraction(optimum, a * u + b * e) if cap is None
             else Fraction(optimum - n * cap.limit, m))
    path = list(moves(streams, certificates, left.lengths, right.lengths, a, b))
    events, cells = left.events, left.cells
    candidates = [score(events, cells)]
    crossing = factor = None
    for step in path:
        before = gap(events, cells)
        events += step.events
        cells += step.cells
        if before < 0 <= gap(events, cells) and crossing is None:
            crossing = step.events, -step.cells
            if cap is None:
                # Relative to either point's dominant normalized coordinate,
                # how large is its other coordinate?
                left_share = Fraction((events - step.events) * u, (cells - step.cells) * e)
                right_share = Fraction(cells * e, events * u)
                factor = (2 - left_share - right_share) / (1 - left_share * right_share)
        candidates.append(score(events, cells))
    if (events, cells) != (right.events, right.cells) or crossing is None:
        raise ArithmeticError("transition missed its final support")

    best, index = min((value, i) for i, value in enumerate(candidates) if value is not None)
    lengths = left.lengths.copy()
    for step in path[:index]:
        for root, change in step.increments:
            lengths[root] += change
    plan = recover(lengths)
    if plan.price(a, b) != optimum or score(plan.events, plan.cells) != best:
        raise ArithmeticError("recovered transition disagrees with predicted costs")

    x, y = crossing
    additive = (Fraction(x * y, x * u + y * e) if cap is None
                else slope * (c * y - d * x - 1))
    if not lower <= best <= lower + additive:
        raise ArithmeticError("transition exceeds the certified gap")
    if factor is not None and best > lower * factor:
        raise ArithmeticError("transition exceeds the certified relative gap")
    return Bound(plan, best, lower, support, len(path), crossing, additive, factor)
