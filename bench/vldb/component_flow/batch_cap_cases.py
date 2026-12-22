"""Negative FIFO inputs for static profiles and causal capacity drops."""

from bisect import bisect_right
from itertools import combinations_with_replacement

from .batch import Limits
from .batch_cases import identical
from .batch_cap import Capacity, fan, tail
from .model import Instance


def profiles():
    for n in range(1, 7):
        for ready in combinations_with_replacement(range(1, n + 1), n):
            if any(i >= end for i, end in enumerate(ready)):
                continue
            for h in range(1, min(n, 5) + 1):
                for word in (16, 24):
                    for slack in sorted({0, 8 * (h - 1), 8 * h}):
                        yield Capacity(ready, h, word, word * n + slack)


def overlap(profile, cuts):
    return max(
        1 + sum(i < cut < profile.last(i) for cut in cuts)
        for i in range(profile.n)
    )


def concentrated(h, d, first, k):
    at = first - 1
    base = fan(h, 3 * h, at)
    augmented = base.augment(d)
    active = (at, *range(first, at + h, d))
    cuts = (first, *tail(augmented, first))
    return base, augmented, identical(base.n, active, k, 16), cuts


def staggered(h, d, k, ends, terminal):
    """One owner per group per pulse with two compulsory phase changes."""
    base = fan(h, 3 * h, 1)
    online = base.augment(d)
    cuts = (2, *(2 + i for i in ends), *tail(online, h))
    owners = [[] for _ in range(base.n)]
    for j, (lo, hi) in enumerate(online.spans(cuts)):
        if lo >= h:
            break
        for r in range(16):
            owner = lo + (r % 2 if hi - lo > 1 else 0)
            if r != int(j == 0):
                owners[owner].append(4 * r)
            owners[owner].append(4 * r + 2)
    first = tuple(4 * r + 1 for r in range(17 - terminal))
    other = tuple(4 * r + 3 for r in range(17))
    postings = Instance(tuple(map(tuple, owners)), (first,) + (other,) * (k - 1))
    return base, online, postings, cuts


def uncertain(h, active, shift):
    ready = 8 + h - 1
    base = fan(h, ready, shift)
    start = shift + h - active
    return base, identical(base.n, range(start, shift + h), 2, 8)


def initial(h):
    n = 8 + h - 1
    return Limits((n,) * n, h)


def reveal(cuts, at, n):
    """Keep the committed batch crossing at, then serialize the tail."""
    pos = bisect_right(cuts, at)
    end = cuts[pos]
    return (*cuts[: pos + 1], *range(end + 1, n + 1)), end - at
