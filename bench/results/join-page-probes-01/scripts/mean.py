"""Minimize expected probes over all advice partitions for tiny uniform cubes."""

import json
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from itertools import product

from bounds import lower
from family import Domain, Index
from oracle import partition


def costs(n, length):
    words = list(product((0, 1), repeat=n))
    count = len(words)
    d = Domain(n)
    data = [Index(d, x).expand(d.b) for x in words]
    starts = d.total - length + 1
    queries = Counter(partition(out[r : r + length] for out in data) for r in range(starts))
    atoms = [sum(1 << j for j, x in enumerate(words) if x[i]) for i in range(n)]
    total = [0] * (1 << count)
    for q, mult in queries.items():
        if len(q) == 1:
            continue
        same = [next(mask for mask in q if mask >> j & 1) for j in range(count)]
        best = [0] * (1 << count)
        for mask in range(1, 1 << count):
            first = (mask & -mask).bit_length() - 1
            if not mask & ~same[first]:
                continue
            left_right = min(
                best[mask & a] + best[mask & ~a] for a in atoms if 0 < mask & a < mask
            )
            best[mask] = mask.bit_count() + left_right
            total[mask] += mult * best[mask]
    return starts, total


def trial(n, length):
    starts, total = costs(n, length)
    states = 1 << n
    full = (1 << states) - 1

    @lru_cache(None)
    def split(mask, k):
        if not mask:
            return 0, ()
        if k == 1:
            return total[mask], (mask,)
        if k >= mask.bit_count():
            return 0, tuple(1 << j for j in range(states) if mask >> j & 1)
        anchor = mask & -mask
        opt = total[mask], (mask,)
        rest = mask ^ anchor
        while rest:
            one = mask ^ rest
            tail, witness = split(rest, k - 1)
            value = total[one] + tail
            if value < opt[0]:
                opt = value, (one,) + witness
            rest = (rest - 1) & (mask ^ anchor)
        return opt

    results = []
    for s in range(n + 1) if n <= 3 else (0, 1, n):
        price, witness = split(full, 1 << s)
        mean = Fraction(price, states * starts)
        low = Fraction(lower(n, length, s)["mean_exact"])
        assert low <= mean
        assert sum(witness) == full and len(witness) <= 1 << s
        assert sum(total[k] for k in witness) == price
        results.append(
            dict(bits=s, optimum=str(mean), lower=str(low), classes=list(map(hex, witness)))
        )
    return dict(n=n, length=length, posts=starts, results=results)


if __name__ == "__main__":
    assert __debug__
    print(
        json.dumps(
            [trial(n, length) for n in (2, 3, 4) for length in (1, n)], indent=2, sort_keys=True
        )
    )
