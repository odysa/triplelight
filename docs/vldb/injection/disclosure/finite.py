"""Enumerate the finite inequality controls independently of the measured history."""
from collections import Counter
from itertools import product

from ..factor_span import require
from .relative import View, direct_leaf, inner_closure, terminal_closure


def direct():
    total = 0
    for d, weight, n, scans, visits in product(range(1, 5), range(1, 6), range(1, 4), range(4), range(5)):
        m = dict(hits=0, lookups=d + 2, searches=1 + d + scans, visits=d + weight + visits)
        v = View(0, "dD", "s", 0, n * weight, m)
        require(direct_leaf(v, n) == (scans + visits,) * 2, "missed direct chain")
        total += 1
    return total


def inner():
    stats = Counter()
    for weight, sibling, other in product(range(1, 5), range(1, 9), range(1, 9)):
        def views(n):
            for bit, leaf in product((0, 1), range(weight + 1)):
                m = dict(lookups=11, traversals=2, discoveries=7, visits=10 + bit*n + leaf)
                yield View(0, "Dsd", "d", 0, n * weight, m), bit*(1 + n)
        for (target, value), (ref, _) in product(views(sibling), views(other)):
            lo, hi = inner_closure(target, sibling, (target, ref))
            require(lo <= value <= hi, "eliminated the actual bit")
            stats.update(checked=1, exact=int(lo == hi))
    return stats


def terminal():
    stats = Counter()
    for u in range(2, 6):
        for active in range(1, u + 1):
            missing = range(u - active + 1)
            for z1, z2, edges, n, a, b in product(missing, missing, (u-1, u*active),
                                                 range(1, 4), (0, 3), (0, 3)):
                m = dict(traversals=1, discoveries=u, visits=edges+2+a,
                         searches=2*active+2, writes=1+active+2+z1, lookups=1+u+2)
                ref = View(0, "sdD", "", 0, 3, m)
                for parity in (0, 1):
                    d = n + parity
                    for searches, incurs in product(range(1, d+1), (n, d*d)):
                        newer = dict(traversals=2, discoveries=u+d, visits=edges+2+b+incurs,
                                     searches=2*active+2+searches, writes=2+active+2+z2, lookups=2+u+2)
                        target = View(0, "sdD", "p", 0, n*3, newer)
                        lo, hi = terminal_closure(target, n, (ref,))
                        require(lo <= incurs+searches <= hi, "eliminated the actual visit count")
                        stats.update(checked=1, exact=int(lo == hi))
    return stats


def verify():
    return dict(direct=direct(), inner=inner(), terminal=terminal())
