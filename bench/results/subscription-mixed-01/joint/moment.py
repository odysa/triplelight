"""Bound the cost of matching a centered load moment across two capacity checks."""

from collections import Counter
from fractions import Fraction as Q

from bounds import Objective
from inventory import CAPACITY
from strong import A, B, pair_swap, partitions


def envelope(case, z):
    """Use ordinary price perturbations to control the large-deficit tail."""
    base = 8 * 1949
    extras = (0, 8, 12, 16)
    charges = {}
    for t in A + B:
        bounds = []
        for p in extras:
            rates = dict(z)
            rates[t] += p
            value, _ = Objective(case, rates).solve()
            bounds.append(base - value)
        charges[t] = bounds
    loss = [max(row) for row in zip(*charges.values(), strict=True)]
    assert loss == [0, 196, 372, 604]
    gains = []
    for m, h, r in [(1, 24, 1), (2, 35, 1), (2, 35, 2), (4, 45, 2)]:
        for d in range(CAPACITY + 1):
            penalty = max(p * d - b for p, b in zip(extras, loss, strict=True))
            assert 4 * m * d * (d - h - 1) <= h * penalty
        gains.append(
            dict(pairs=m // r, endpoints_per_pair=r, h=h, gain=str(Q(m, 2 * (r + h))))
        )
    return dict(extras=extras, lost_eighths=charges, maximum=loss, slopes=gains)


def split(case, ids, blocks):
    by_column = {c: j for j, block in enumerate(blocks) for c in block}
    groups = [set() for _ in blocks]
    for i in ids:
        groups[by_column[case.terms[i][1] % case.width]].add(i)
    return tuple(map(frozenset, groups))


def discard(case, ids, blocks, joint, denom):
    """At zero tolerance each block erases with probability 1/denom."""
    live = frozenset(i for i in ids if 56 in case.span(i))
    if joint:
        targets = [live]
    else:
        targets = [g for g in split(case, live, blocks) if g]
    assert len(targets) <= len(blocks) <= denom
    yield ids, denom - len(targets)
    for t in targets:
        yield ids - t, 1


def altered(case, pair, blocks, omit, denom):
    projected = [Counter() for _ in blocks]
    cost = second = mass = 0
    assert (56 in omit) != (57 in omit)
    for ids in pair:
        for keep, count in discard(case, ids, blocks, 57 in omit, denom):
            assert count > 0
            bill, loads = case.price(keep)
            assert all(x <= CAPACITY or t in omit for t, x in enumerate(loads))
            for law, part in zip(projected, split(case, keep, blocks), strict=True):
                law[part] += count
            cost += count * bill
            second += count * (loads[56] - CAPACITY) ** 2
            mass += count
    assert mass == 2 * denom
    return projected, Q(cost, mass), Q(second, mass)


def upper(case, raw, rows, blocks):
    """Confirm full block distributions from actual weighted histories at zero tolerance."""
    pair = pair_swap(case, raw, set(rows[0]["flip"]))
    live = [frozenset(i for i in ids if 56 in case.span(i)) for ids in pair]
    sums = [sum(len(g) ** 2 for g in split(case, ids, blocks)) for ids in live]
    squares = Q(sum(sums), 2)
    divisor = CAPACITY**2 + 2 - squares
    assert divisor.denominator == 1 and divisor > len(blocks)
    denom = int(divisor)
    delta = (
        sum(case.price(ids - g)[0] for ids, g in zip(pair, live, strict=True))
        - 2 * 1949
    )
    assert delta == 259
    gain = Q(delta, 2 * denom)
    ref = None
    for row in rows:
        actual = pair_swap(case, raw, set(row["flip"]))
        marginals, bill, moment = altered(case, actual, blocks, row["omit"], denom)
        assert bill == 1949 + gain and moment == Q(CAPACITY**2, denom)
        if ref is None:
            ref = marginals
        else:
            assert ref == marginals
    return dict(
        count=len(blocks),
        largest=max(map(len, blocks)),
        squares=int(squares),
        divisor=denom,
        gain=str(gain),
    )


def certify(case, z, lifted, rows):
    pair = [ids for _, ids in lifted]
    singles = tuple({i} for i in range(case.width))
    ceilings = [
        upper(case, pair, rows, blocks) for blocks in (singles, *partitions(case, pair))
    ]
    assert [r["gain"] for r in ceilings] == ["259/7946", "259/1094", "259/1742"]
    return dict(envelope=envelope(case, z), erasures=ceilings)
