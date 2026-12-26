"""Audit a fixed selected-cell sequence, independently of graph traversal."""

from fractions import Fraction
from math import isqrt
from typing import NamedTuple


class Lag(NamedTuple):
    selected: int
    distinct: int
    opposite: int
    best: int


class Report(NamedTuple):
    selected: int
    distinct: int
    opposite: int
    peak: Fraction | None
    first_lag: Lag | None


def _ratio(f, u, r):
    return max(Fraction(r, u), Fraction(f, r))


def _label(x):
    return type(x) is int and 0 <= x < 2**64


def verify_stream(cells, paired):
    """Check one exact Boolean per selected key and the optimal prefix envelope.

    Each key is a (head, preceding neighbor) tuple with None for the first
    attempt on a list. This validates a supplied stream, not its provenance.
    """
    seen = set()
    f = r = 0
    lag = None
    peak = lower = Fraction(0)
    for cell, buy in zip(cells, paired, strict=True):
        if type(cell) is not tuple or len(cell) != 2:
            raise ValueError("expected a pair of cell coordinates")
        head, previous = cell
        if not _label(head) or (previous is not None and not _label(previous)):
            raise ValueError("invalid cell label")
        f += 1
        seen.add(cell)
        u = len(seen)
        if type(buy) is not bool or buy != (r * (r + 1) < f * u):
            raise ValueError(f"incorrect opposite purchase at step {f}")
        r += buy
        if not u <= r <= f:
            raise AssertionError("prefix funding invariant failed")

        # The real minimum occurs at sqrt(f*u). Compare its neighboring
        # integers exactly, without using the policy's product comparison.
        floor = isqrt(f * u)
        best = min((floor, floor + 1), key=lambda i: _ratio(f, u, i))
        actual = _ratio(f, u, r)
        point = _ratio(f, u, best)
        if lag is None and actual > point:
            lag = Lag(f, u, r, best)
        peak = max(peak, actual)
        lower = max(lower, point)
        if peak != lower:
            raise AssertionError(f"worse than the prefix envelope at step {f}")
    return Report(f, len(seen), r, peak if f else None, lag)
