"""Whole-block marginals for every family of supports on subscription 29."""

from collections import Counter
from fractions import Fraction
from itertools import product

from bounds import Objective, special
from inventory import CAPACITY

A = (56, 57)
B = (216, 217)
G = frozenset([12, 119])
E = frozenset([66, 152, 165, 221])
F = frozenset([70])
START = frozenset([119, 165])


def lift(base):
    (f, x), (g, y) = base
    assert f == g == Fraction(1, 2) and 1848 in x and 1834 not in y
    return [(f, x - {1848}), (g, y | {1834})]


def pair_swap(case, histories, swap):
    x, y = histories
    flip = {i for i in x ^ y if case.terms[i][1] % case.width in swap}
    return x ^ flip, y ^ flip


def partitions(case, histories):
    """The same seven varying columns can be packaged with either set of constants."""
    x, y = histories
    varying = {case.terms[i][1] % case.width for i in x ^ y}
    fixed = frozenset(range(case.width)) - G - E - F
    assert varying <= G | E | F and len(fixed) == 221
    groups = (E | fixed, G, F), (G | fixed, E, F)
    assert [tuple(map(len, p)) for p in groups] == [(225, 2, 1), (223, 4, 1)]
    return groups


def signature(case, paths, blocks):
    """Each block retains a distribution of entire projected histories."""
    return tuple(
        Counter(
            frozenset(i for i in p if case.terms[i][1] % case.width in block)
            for p in paths
        )
        for block in blocks
    )


def upper(case, paths, masks, twice):
    assert [p for p, _ in paths] == [Fraction(1, 2)] * 2
    start = pair_swap(case, [ids for _, ids in paths], START)
    groups = partitions(case, start)
    required = [signature(case, start, partition) for partition in groups]
    evidence = []
    for omit, swap in masks:
        pair = pair_swap(case, start, swap)
        assert [signature(case, pair, partition) for partition in groups] == required
        (a, m), (b, n) = map(case.price, pair)
        assert a + b == twice
        assert set(omit) == {
            t
            for t, (level, r) in enumerate(zip(m, n, strict=True))
            if max(level, r) > 64
        }
        assert all(sorted((m[i], n[i])) == [63, 65] for i in omit)
        evidence.append(
            dict(
                omit=omit,
                flip=sorted(START ^ swap),
                bills=[a, b],
                four=[[m[i], n[i]] for i in A + B],
            )
        )
    return evidence


def moments(neither, first):
    """Check the integer envelope and the endpoints for one shared second moment."""
    k = CAPACITY
    checks = 0
    for x in range(-k, 2 * 228 - k + 1):
        if x <= 0:
            assert x * x <= -k * x
        assert 2 * max(x, 0) <= x * x + x
        for y in range(-k, 1):
            assert (x + y + 1) // 2 <= max(0, x)
            checks += 1

    def m56(row, own):
        assert own not in row["omit"]
        return Fraction(sum((l56 - k) ** 2 for l56 in row["four"][0]), 2)

    # The 1949 witness has a one-unit moment mismatch.
    left, right = m56(neither[2], 56), m56(neither[0], 57)
    assert (left, right) == (0, 1)
    # Both checks can use this same 1949.5 witness at zero tolerance.
    same = m56(first[0], 56)
    assert m56(first[0], 57) == same == Fraction(1, 2)
    examples = []
    for tolerance in (Fraction(0), Fraction(1, 2), Fraction(127, 128), Fraction(1)):
        lo = Fraction(1 - tolerance, 2 * k)
        hi = Fraction(1 - tolerance, 2)
        match56 = left * tolerance + same * (1 - tolerance)
        match57 = right * tolerance + same * (1 - tolerance)
        assert match57 - match56 == tolerance
        assert 0 <= lo <= hi and (lo > 0) == (tolerance < 1)
        examples.append(
            dict(tolerance=str(tolerance), lower_gain=str(lo), upper_gain=str(hi))
        )
    return dict(excess_controls=checks, compared_gap=56, examples=examples)


def verify(case, z, variants, valid):
    assert (
        case.peak_degree == 5
        and case.width == 228
        and not case.full
        and case.gaps == 320
    )
    changed = lift(variants["pair"])
    assert [case.price(p)[0] for _, p in changed] == [1940, 1958]
    options = []
    for a, b in product(A, B):
        flip = E if a == 57 else frozenset()
        if (a == 57) ^ (b == 217):
            flip = flip | F
        options.append(((a, b), flip))
    none = upper(case, changed, options, 3898)
    first = upper(case, variants["first"], [((216,), set()), ((217,), F)], 3899)
    second = upper(case, variants["second"], [((56,), set()), ((57,), E)], 3899)
    bill, live = case.price(valid)
    assert bill == 1950 and max(live) <= 64
    for record in none:
        for t, loads in zip(A + B, record["four"], strict=True):
            assert sum(loads) == 128
            assert sum((level - 64) ** 2 for level in loads) == 2 * int(
                t in record["omit"]
            )
    assert all(z[t] == 4 for t in A + B)
    bounds = []
    for a, b in product([False, True], repeat=2):
        charges = [special(q) for chosen, q in [(a, 56), (b, 216)] if chosen]
        value, trace = Objective(case, z, charges).solve()
        assert value == 8 * 1949 + 4 * (a + b)
        bounds.append({"A": a, "B": b, "numerator": value, "stays": len(trace)})
    return dict(
        neither=none,
        A_only=first,
        B_only=second,
        both=bill,
        lower=bounds,
        moment=moments(none, first),
    )
