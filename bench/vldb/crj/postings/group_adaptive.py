"""Exact one-pass adaptive split game on the 128-label instance.

The four-rank subgame supplies a lower bound. To certify the full game,
also bound every later placement under the proposed randomized strategy.
"""
from fractions import Fraction as F
from functools import cache
from itertools import product
from math import lcm

from .group_basis import solve
from .group_random_report import panel

PROBES = 3
RANKS = 4
EXCESS = 6


def last_rank(allocation):
    return max(i for i, n in enumerate(allocation, 1) if n)


SPLITS = tuple(sorted(((*x, EXCESS-sum(x)) for x in product(range(EXCESS+1), repeat=RANKS-1)
                       if sum(x) <= EXCESS), key=last_rank))
LAST = tuple(map(last_rank, SPLITS))


def decode(code):
    """Preorder decisions. Zero stops, 1..4 probe. An observed final hit is implicit."""
    if not isinstance(code, str):
        raise ValueError("tree must be encoded as a digit string")
    actions = iter(code)

    def node(remaining, seen):
        if len(seen) == PROBES:
            return ()
        token = next(actions, "")
        if token == "0":
            return ()
        if len(token) != 1 or token not in "1234":
            raise ValueError("missing or invalid probe action")
        j = int(token)-1
        if j in seen:
            raise ValueError("repeated probe")
        return j, tuple(node(remaining-x, seen | {j}) for x in range(remaining))

    tree = node(EXCESS, set())
    if next(actions, ""):
        raise ValueError("unconsumed probe action")
    return tree


def play(tree, allocation, h):
    """Return the saving versus probing the mandatory side alone."""
    remaining, cost = EXCESS, 0
    while tree:
        j, options = tree
        x = allocation[j]
        remaining -= x
        cost += 1
        if not remaining:
            return h-cost
        tree = options[x]
    return -cost


def response(prior, h):
    """Maximize expected saving by branching on every possible positive observation."""
    common = lcm(*(p.denominator for p in prior))
    weights = [int(common*p) for p in prior]

    @cache
    def best(ids, remaining, available):
        mass = sum(weights[i] for i in ids)
        if remaining == 0:
            return h*mass
        if len(available) == RANKS-PROBES:
            return 0
        result = 0
        for j in available:
            by_reply = {}
            for i in ids:
                by_reply.setdefault(SPLITS[i][j], []).append(i)
            value = sum(best(tuple(group), remaining-x, available-{j}) for x, group in by_reply.items())
            result = max(result, value-mass)
        return result

    root = tuple(i for i, p in enumerate(weights) if p)
    saving = best(root, EXCESS, frozenset(range(RANKS)))
    best.cache_clear()
    baseline = sum(w*(h-i) for w, i in zip(weights, LAST, strict=True))
    return F(baseline-saving, common)


def verify(charged, basis):
    """Solve the proposed basis, then verify the full saddle independently."""
    case = panel(4, charged)
    base = case.cap-case.s
    labels = list(case.labels())
    h = base-int(charged)
    if case.s != PROBES or labels[RANKS-1][0] != 1:
        raise ValueError("the 128-label game changed")
    rows = basis["rows"]
    trees = [decode(code) for code in basis["trees"]]
    if (not rows or len(trees) != len(rows) or len(set(rows)) != len(rows)
            or not all(type(i) is int and 0 <= i < len(SPLITS) for i in rows)):
        raise ValueError("need a square basis on distinct valid splits")
    # In this subgame the regret is h minus last rank and saving.
    # Shift by the extra probe allowance to obtain positive matrix entries.
    matrix = [[PROBES+LAST[i]+play(tree, SPLITS[i], h) for i in rows] for tree in trees]
    dual = solve(matrix)
    mass = solve(list(zip(*matrix, strict=True)))
    if min(dual) < 0 or min(mass) < 0 or sum(dual) != sum(mass):
        raise ValueError("invalid basis weights")
    prior = [F(0)]*len(SPLITS)
    for i, w in zip(rows, dual, strict=True):
        prior[i] = w/sum(dual)
    law = [(tree, p/sum(mass)) for tree, p in zip(trees, mass, strict=True) if p]
    lower = response(prior, h)
    upper = max(h-i-sum(w*play(tree, x, h) for tree, w in law)
                for i, x in zip(LAST, SPLITS, strict=True))
    # In the full game any later incumbent placement costs the old
    # procedure at least b_5. A non-stopping draw can use at most s probes.
    active = sum(w for tree, w in law if tree)
    tail = base-labels[RANKS][1]+PROBES*active
    if tail > upper or lower != upper or lower < 0:
        raise ValueError("basis does not certify a full-game equilibrium")
    return dict(regret=str(lower), tail_bound=str(tail), probe_probability=str(active),
                splits=len(SPLITS), adversary=sum(p > 0 for p in prior), trees=len(law))
