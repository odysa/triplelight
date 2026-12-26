"""Minimax search against Clipped subject to the two original comparison budgets."""

from collections import Counter
from dataclasses import dataclass
import json

from . import role_regret as model
from .role_costs import require
from .role_regret_study import Pool


@dataclass(frozen=True)
class Rule:
    slack: int
    low: int
    order: bytes


def select(n, m):
    """Optimize the loss to Clipped, then the first surviving key's price."""
    d, f = model.contracts(n, m, False)
    clipped = model.clipped(n, m)
    if all(c <= v+2 for c, v in zip(clipped, f, strict=True)):
        return Rule(0, 1, b"")
    caps = model.caps(d, f, 2)
    slack = model.no_loss(caps, clipped)
    require(1 <= slack <= 2, "cannot meet three envelopes")
    deadlines = model.caps(caps, clipped, slack)
    for low in range(1, deadlines[0]+1):
        deadlines[0] = low
        if model.excess(deadlines) == 0:
            order = model.tree(deadlines)
            depths = model.extract(order)
            require(depths[0] == low and all(p <= q for p, q in zip(depths, deadlines, strict=True)),
                    "shape violates its budgets")
            return Rule(slack, low, order)
    raise AssertionError("feasible decision tree is missing")


def spans():
    for n in range(3, 129):
        for m in range(3, n+1):
            yield n, m


def possible(n, m):
    return n >= 11 and 9 <= m < n <= 128


def address(n, m):
    """Unsigned implementation must test possible(n,m) before the subtractions."""
    return (n-10)*(n-9)//2-1+(m-9)


def shapes():
    pool = Pool()
    counts, lows, families = Counter(), Counter(), Counter()
    first = {}
    for n, m in spans():
        rule = select(n, m)
        counts[rule.slack] += 1
        lows[rule.low] += 1
        first.setdefault(str(rule.slack), [n, m])
        families[f"{rule.slack}/{rule.low}"] += 1
        if not possible(n, m):
            require(not rule.order, "unmapped exception")
            continue
        require(len(pool.roots) == address(n, m), "root offset mismatch")
        pool.register(rule.order)
    return pool, dict(slack=counts, low=lows, cases=families, first=first)


def buckets(pool):
    """Group by subtree size, assigning all root templates first within each size."""
    sizes = [0]
    for j, (p, a, b) in enumerate(pool.nodes[1:], 1):
        require(a < j and b < j and p == sizes[a], "invalid subtree")
        sizes.append(p + 1 + sizes[b])
    by_width = [[] for _ in range(129)]
    assigned = set()
    for j in pool.roots+list(range(1, len(pool.nodes))):
        if not j or j in assigned:
            continue
        by_width[sizes[j]].append(j)
        assigned.add(j)
    require(len(assigned)+1 == len(pool.nodes), "missing pointer")
    return by_width


if __name__ == "__main__":
    p, profile = shapes()
    print(json.dumps(dict(profile, nodes=len(p.codes), roots=len(p.roots)), indent=2, sort_keys=True))
