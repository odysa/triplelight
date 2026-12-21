"""Pressure-test both arm choices against all feasible partner orders."""
import argparse
from collections import Counter
from itertools import accumulate, product
import json
from random import Random

from .lifetime_balance import Problem, replay


def _zero(a, b):
    m, n = len(a), len(b)
    return Problem(a, b, (0,)*m, (0,)*n, ((0,)*n,)*m)


def _axes(n):
    for increments in product(range(2), repeat=n):
        z = tuple(accumulate(increments))
        for rest in sorted({0, z[-1]}):
            yield z, rest


def _exhaustive():
    for m, n in ((1, 1), (2, 2), (2, 3), (3, 2)):
        for left in product(_axes(n), repeat=m):
            for right in product(_axes(m), repeat=n):
                a, r = zip(*left)
                b, c = zip(*right)
                yield Problem(a, b, r, c, ((0,)*n,)*m)
    for starts in product(range(4), repeat=6):
        axes = tuple(tuple(int(j >= h) for j in range(3)) for h in starts)
        yield _zero(axes[:3], axes[3:])


def _mixed():
    rng = Random(381292)
    for test in range(10000):
        m, n = (rng.randint(1, 7) for _ in range(2))
        latent = [[rng.randrange(31) for _ in range(n)] for _ in range(m)]
        x = [[rng.randrange(v+1) for v in z] for z in latent]
        a = tuple(tuple(accumulate(z)) for z in x)
        b = tuple(tuple(accumulate(latent[i][j]-(x[i][j] if test % 2 else 0)
                                   for i in range(m))) for j in range(n))
        r = tuple(rng.randrange(z[-1]+1) for z in a)
        c = tuple(rng.randrange(z[-1]+1) for z in b)
        u = tuple(tuple(int(test % 3 > 0)*rng.randrange(15) for _ in range(n)) for _ in a)
        yield Problem(a, b, r, c, u)


def _lattice(p):
    # Optional independent comparator from the head-pairs study.
    from lifetimes import Matrix
    data = Matrix.measure(p.rows, p.columns, p.output)
    rows = tuple(a-b for a, b in zip(data.rows, p.retained_rows, strict=True))
    cols = tuple(a-b for a, b in zip(data.cols, p.retained_columns, strict=True))
    return Matrix(data.acquire, rows, cols).optimize()[0]


def _test(axis, lattice):
    totals = Counter()
    for p in axis:
        optimum = p.exact()
        if lattice and _lattice(p) != optimum:
            raise ArithmeticError("strip lattice disagrees with complete ideal DP")
        totals["matrices"] += 1
        for tie in (0, 1):
            score = replay(p, optimum, tie=tie)
            totals.update(score)
            totals["schedules"] += 1
            totals["tight"] += int(optimum > 0 and score["peak"] == 2*optimum)
            if any(map(sum, p.output)):
                other = replay(p.fold(), optimum, tie=tie)
                totals["row_folded"] += 1
                totals["fold_peak"] += other["peak"]
                totals["fold_more"] += int(other["peak"] > score["peak"])
                totals["fold_less"] += int(other["peak"] < score["peak"])
    return totals


def _analytic(p, opt, peak, *, exact=False, **kwargs):
    if exact and p.exact(kwargs.get("scratch")) != opt:
        raise ArithmeticError("incorrect analytic optimum")
    result = replay(p, opt, **kwargs)
    if result["peak"] != peak:
        raise ArithmeticError(("incorrect family peak", result, opt, peak))
    return result


def _families():
    ledger = {}
    for tie in (0, 1):
        x, y = ((0, 0), (0, 0)), ((0, 1), (1, 1))
        p = _zero(y, x) if tie else _zero(x, y)
        ledger[f"lower-{tie}"] = _analytic(p, 1, 2, exact=True, tie=tie)
    for n in (3, 4, 5, 6, 7, 16, 32):
        # Scratch on the hidden inner corner after both strips complete.
        z = tuple((int(i >= 2),)*n for i in range(n))
        p = _zero(z, z)
        for tie in (0, 1):
            ledger[f"scratch-{n}-{tie}"] = _analytic(
                p, n-1, 3*n-5, exact=n <= 7, scratch={(1, 1): n-1}, tie=tie)
        # Violates the monotonicity hypothesis on both axes.
        z = ((1,)+(0,)*(n-1),)*n
        p = _zero(z, z)
        ledger[f"shrink-{n}"] = _analytic(
            p, 2, 2*n-2, exact=n <= 7, monotone=False)
        # Total-arm control and one late cell carrying private scratch.
        h = n-2
        p = _zero(((0,)*n,)*n, (tuple(min(i, h) for i in range(n)),)+((1,)*n,)*(n-1))
        ledger[f"total-{n}"] = _analytic(p, h, 2*h+1, exact=n <= 7, external=False)
        ledger[f"total-scratch-{n}"] = _analytic(
            p, h, 3*h, exact=n <= 7, external=False, scratch={(0, n-1): h-1})
    return ledger


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lattice", action="store_true", help="also check lifetimes.Matrix")
    args = parser.parse_args()
    print(json.dumps(dict(families=_families(), exhaustive=_test(_exhaustive(), args.lattice),
                          mixed=_test(_mixed(), args.lattice)), indent=2, sort_keys=True))
