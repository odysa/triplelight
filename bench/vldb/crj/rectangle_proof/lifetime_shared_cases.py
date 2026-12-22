"""Conditional storage controls for shared allocations. No native measurements."""
from collections import Counter
from itertools import permutations
import json

from .lifetime_matching import _ledger
from .lifetime_monge import Monge
from .lifetime_shared import Allocation, Shared
from .lifetime_shared_checks import cases


def _matching(mask, seed, keep, ticket):
    for i, j in enumerate(mask):
        if seed:
            yield Allocation(seed, keep, ((i, 0),), (i,))
            yield Allocation(seed, keep, ((0, i),), (), (i,))
        yield Allocation(ticket, 0, ((i, j),), (i,), (j,))


def _controls():
    out = []
    profiles = (([2, 3, 1, 0], 0, 71014), ([0, 1, 2, 5, 7, 6, 4, 3], 0, 78958),
                (range(32), 0, 189342), (range(32), 3216, 282774))
    for mask, keep, fixed in profiles:
        n, seed, ticket = len(mask), 2192+keep, 5440
        shared = Shared(n, n, _matching(mask, seed, keep, ticket)).exact()
        split = Monge(n, n, _ledger(mask, seed, ticket), ([keep]*n, [keep]*n)).exact()
        if not shared <= split <= shared+ticket:
            raise ArithmeticError("pair reuse")
        out.append(dict(n=n, keep=keep, split=split+fixed, shared=shared+fixed, gap=split-shared))
    return out


def _permutations():
    count = 0
    for n in range(1, 7):
        for mask in permutations(range(n)):
            shared = Shared(n, n, _matching(mask, 0, 0, 1)).exact()
            split = Monge(n, n, _ledger(mask, 0, 1)).exact()
            if shared+1 != split:
                raise ArithmeticError("unit fee")
            count += 1
    return count


def _sharing(n):
    # A shared column object vs n independent row objects.
    triggers = tuple((0, j) for j in range(n))
    cols = Allocation(n+1, 0, triggers, (), tuple(range(n)))
    private = [Allocation(n, 0, ((i, 0),), (i,)) for i in range(n)]
    real = Shared(n, n, [cols]+private)
    split = Shared(n, n, private+[Allocation(n+1, 0, (t,), (), (t[1],)) for t in triggers])
    good, bad = 2*n+1, n*n+n+1
    if real.exact() != good or split.exact() != bad:
        raise ArithmeticError("overestimate")
    if not (real.word(good).startswith("r") and split.word(bad).startswith("c")):
        raise ArithmeticError("wrong first move")

    # Disjoint row pairs use one object per pair in a single column.
    linked = [Allocation(1, 0, ((i, 0), (n+i, 0)), (i, n+i)) for i in range(n)]
    independent = [Allocation(1, 0, ((i, 0),), (i,)) for i in range(2*n)]
    if Shared(2*n, 1, linked).exact() != n or Shared(2*n, 1, independent).exact() != 1:
        raise ArithmeticError("underestimate")
    return dict(n=n, forced_column=bad, row_first=good, waiting=n, independent=1)


def _last_touch(n):
    # Here an object expires at its last *cell*, before clock retirement.
    def run(order):
        active, high = Counter(), 0
        for i, j in order:
            d = i+j
            active[d] += 1
            high = max(high, len(active))
            if active[d] == min(d+1, 2*n-d-1):
                del active[d]
        return high

    strips = [(i, j) for i in range(n) for j in range(n)]
    tilted = sorted(strips, key=sum)
    if run(tilted) != 1 or run(strips) < n-1 or run([(j, i) for i, j in strips]) < n-1:
        raise ArithmeticError("early refunds")
    return dict(n=n, diagonal=1, strip_prefix=n-1, full_row_sweep=run(strips))


def _large(n):
    stats = Counter()
    for cost, pattern in ((1, range(n)), (n, range(n-1, -1, -1))):
        check = Shared(n, n, _matching(pattern, 0, 0, 1))
        word = check.word(cost, stats=stats)
        if not word or len(word) != 2*n or check.possible(cost-1, stats=stats):
            raise ArithmeticError("large profile")
    return dict(n=n, cells=n*n, identity=1, reversal=n, **stats)


if __name__ == "__main__":
    sizes = (2, 3, 8, 32, 128)
    print(json.dumps(dict(**cases(), controls=_controls(), permutations=_permutations(),
                          mispriced=[_sharing(n) for n in sizes],
                          early=[_last_touch(n) for n in sizes], sparse=_large(32768)), indent=2))
