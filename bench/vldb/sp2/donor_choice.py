"""Exact whole-frame POS choices on a path of OSP donors.

Every eligible descriptor saves a positive number of POS bytes. If all
its donors are already fetched the descriptor is always preferable.
The price of the mandatory POS scan drops out of the comparison.
"""
from typing import NamedTuple


class Offer(NamedTuple):
    pos: int
    saved: int
    first: int
    last: int


def independent(offers, lengths, call, cold=1, scale=1):
    """No reuse. Each projected descriptor requests its own contiguous range."""
    return [o for o in offers if scale * o.saved >= cold * (sum(lengths[o.first:o.last + 1]) + call)]


def optimal(offers, lengths, call, cold=1, scale=1):
    """Maximum scale * bytes_saved - cold * read_cost, with optimal batching.

    A run is a contiguous sequence of physical OSP frames. Starting
    one costs 'call' in addition to the bytes read, including overreads.
    The two states record whether the previous frame is in a run.
    """
    if call < 0 or not 0 <= cold <= scale or scale == 0 or not all(b > 0 for b in lengths):
        raise ValueError("bad price")
    solo, pair = [0] * len(lengths), [0] * len(lengths)
    for offer in offers:
        i, j = offer.first, offer.last
        if not (0 <= i <= j < len(lengths) and j - i <= 1 and offer.saved > 0):
            raise ValueError("invalid donor request")
        reward = solo if i == j else pair
        reward[j] += scale * offer.saved

    # Maximize gain and prefer fewer bytes stored on an exact price tie.
    closed = (0, 0)
    active = None
    previous = []
    for size, one, two in zip(lengths, solo, pair):
        idle = active is not None and active > closed
        start = (closed[0] + one - cold * (size + call), closed[1] + one)
        if active is not None:
            extend = (active[0] + one + two - cold * size, active[1] + one + two)
        carry = active is not None and extend > start
        previous.append((idle, carry))
        closed, active = active if idle else closed, extend if carry else start

    selected = [False] * len(lengths)
    state = active is not None and active > closed
    for i in reversed(range(len(lengths))):
        selected[i] = state
        state = previous[i][state]
    return [o for o in offers if selected[o.first] and selected[o.last]]


def price(choices, lengths, call, *, reuse):
    """Independently rescore a fixed subset, including optimal gap overreads."""
    saved = sum(o.saved for o in choices)
    hits = [j for o in choices for j in range(o.first, o.last + 1)]
    unique = set(hits)
    if reuse:
        # Joining consecutive demands can always save exactly one call.
        # The intervening bytes are the only extra cost of that choice.
        payload = calls = 0
        previous = None
        for i in range(len(lengths)):
            if i not in unique:
                continue
            gap = sum(lengths[previous + 1:i]) if previous is not None else None
            if gap is None or gap > call:
                calls += 1
            else:
                payload += gap
            payload += lengths[i]
            previous = i
    else:
        payload = sum(lengths[i] for i in hits)
        calls = len(choices)
    charged = payload + call * calls
    return dict(selected=len(choices), saved=saved, donors=len(unique),
                payload=payload, calls=calls, charged=charged, gain=saved - charged)


def envelope(offers, lengths, call):
    """All supported (saved, charged) pairs on the mixture interval [0, 1]."""
    from fractions import Fraction

    def solve(p):
        chosen = optimal(offers, lengths, call, p.numerator, p.denominator)
        score = price(chosen, lengths, call, reuse=True)
        return score["saved"], score["charged"], score["selected"]

    warm, cold = solve(Fraction(0)), solve(Fraction(1))
    yield Fraction(0), warm
    pending = [(warm, cold)]
    while pending:
        a, b = pending.pop()
        if a[:2] == b[:2]:
            continue
        # Affine endpoint winners intersect here. If no other line rises
        # above both at this point, they cover the entire current range.
        p = Fraction(a[0] - b[0], a[1] - b[1])
        mid = solve(p)
        if mid[:2] in (a[:2], b[:2]):
            yield p, b
        else:
            pending.extend(((mid, b), (a, mid)))
