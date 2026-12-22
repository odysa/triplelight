"""Finite tests of refund-weighted release markers, including opposite cuts."""
from collections import Counter
from itertools import combinations, product
import json
from random import Random

from .lifetime_balance import Problem
from .lifetime_checks import _mixed, _zero
from .lifetime_markers import words
from .lifetime_stride import Strip, _largest_run, by_refund, decode, project, spacing


def _subsets(length):
    return tuple(part for k in range(length+1)
                 for part in combinations(range(1, length+1), k))


def _greedy():
    stats = Counter()
    for length in range(7):
        sets = _subsets(length)
        for refunds in product(range(4), repeat=length):
            bounds = [(part, _largest_run(refunds, part)) for part in sets]
            for cap in range(sum(refunds)+1):
                chosen = spacing(refunds, cap)
                eligible = [part for part, bound in bounds if bound <= cap]
                optimum = max(eligible, key=lambda part: (-len(part), part))
                if chosen != optimum or _largest_run(refunds, chosen) > cap:
                    raise ArithmeticError(("unnecessary marker", refunds, cap, chosen))
                stats["budgets"] += 1
            stats["vectors"] += 1
    return stats


def _direct(p, path):
    i = j = current = peak = 0
    m, n = len(p.rows), len(p.columns)
    for mark in path:
        if mark == "R":
            cells = ((i, k) for k in range(j, n))
        else:
            cells = ((k, j) for k in range(i, m))
        for x, y in cells:
            current += p.price(x, y)
            peak = max(peak, current)
        if mark == "R":
            current -= p.rows[i][-1]-p.retained_rows[i]
            i += 1
        else:
            current -= p.columns[j][-1]-p.retained_columns[j]
            j += 1
    return max(peak, current+p.price(i, j))


def _cases(m, n):
    yield _zero(((0,)*n,)*m, ((1,)*m,)*n)
    yield _zero(((1,)*n,)*m, ((0,)*m,)*n)
    a = tuple(tuple((i+1)*(j+1) for j in range(n)) for i in range(m))
    b = tuple(tuple((j+1)*(i+2) for i in range(m)) for j in range(n))
    yield Problem(a, b, tuple(i % 3 for i in range(m)), tuple(j % 2 for j in range(n)),
                  tuple(tuple((i+j) % 2 for j in range(n)) for i in range(m)))


def _grids():
    stats = Counter()
    for m, n in product(range(1, 6), repeat=2):
        for p in _cases(m, n):
            optimum = p.exact()
            ledger, total = Strip.price(p)
            best = None
            for guide in words(m-1, n-1):
                stats["paths"] += 1
                direct = _direct(p, guide)
                best = direct if best is None else min(best, direct)
                for rs, cs, tail in product(_subsets(m-1), _subsets(n-1), "RC"):
                    before, _, _ = ledger.check(guide, total, rs, cs, tail=tail, stats=stats)
                    if before != direct:
                        raise ArithmeticError(("wrong pre-release fee", guide))
            if best != optimum:
                raise ArithmeticError(("lost order", m, n, best, optimum))
            stats["grids"] += 1
    return stats


def _random():
    stats = Counter()
    rng = Random(24618)
    for p in _mixed():
        m, n = len(p.rows), len(p.columns)
        chosen = list("R"*(m-1)+"C"*(n-1))
        rng.shuffle(chosen)
        word = "".join(chosen)
        ledger, total = Strip.price(p)
        cases = [(tuple(range(h, m, h)), tuple(range(h, n, h))) for h in (1, 2, 3, 7)]
        cap = rng.randrange(101)
        cases.append((spacing(ledger.rows, cap), spacing(ledger.columns, cap)))
        for rs, cs in cases:
            for tail in "RC":
                _, _, limit = ledger.check(word, total, rs, cs, tail=tail, stats=stats)
                if (rs, cs) == cases[-1] and limit > cap:
                    raise ArithmeticError("payment cap exceeded")
        stats["grids"] += 1
    return stats


def _reveal(ledger, budget, word, tail):
    rows, columns = iter(ledger.rows), iter(ledger.columns)
    m, n = len(ledger.rows)+1, len(ledger.columns)+1
    decoder = by_refund(m, n, budget, word, tail=tail)
    moves = []
    side = next(decoder, None)
    while side is not None:
        moves.append(side)
        price = next(rows if side == "R" else columns)
        try:
            side = decoder.send(price)
        except StopIteration:
            break
    if len(moves) != m+n-2:
        raise ArithmeticError("missing a terminal refund")
    return "".join(moves)


def _feedback():
    stats = Counter()
    for m, n in product(range(1, 6), repeat=2):
        for p in _cases(m, n):
            ledger, total = Strip.price(p)
            limit = max(sum(ledger.rows), sum(ledger.columns))
            for cap in sorted({0, 1, limit//3, limit}):
                rs, cs = spacing(ledger.rows, cap), spacing(ledger.columns, cap)
                q = min(m-1, sum(ledger.rows)//(cap+1))-len(rs)
                r = min(n-1, sum(ledger.columns)//(cap+1))-len(cs)
                if min(q, r) < 0:
                    raise ArithmeticError("marker bound too small")
                for guide in words(m-1, n-1):
                    short = project(guide, rs, cs)
                    for tail in "RC":
                        raw = _reveal(ledger, cap, short, tail)
                        if raw != decode(m, n, rs, cs, short, tail=tail):
                            raise ArithmeticError("forecast-free recovery diverged")
                        stats["reconstructions"] += 1
                        long_r, long_c = "R"*(m-1-len(rs)), "C"*(n-1-len(cs))
                        for extra in ("R"*q+"C"*r, "C"*r+"R"*q,
                                      long_r+long_c, long_c+long_r):
                            paid = _reveal(ledger, cap, short+extra, tail)
                            stats["tail_changes"] += int(paid != raw)
                            _, _, price = ledger.check(guide, total, rs, cs, tail=tail,
                                                       stats=stats, restored=paid)
                            if price > cap:
                                raise ArithmeticError("terminal payment unpaid")
    return stats


def _tight():
    stats = Counter()
    for h in range(2, 18):
        p = _zero(((0,)*h,)*h, ((1,)*h,)*h)
        ledger, total = Strip.price(p)
        if ledger.check("C"*(h-1)+"R"*(h-1), total, (), (), tail="R",
                        stats=stats) != (1, h, h-1):
            raise ArithmeticError(("tightness", h))
    return stats


if __name__ == "__main__":
    print(json.dumps(dict(minimum=_greedy(), all_orders=_grids(), feedback=_feedback(),
                          mixed=_random(), tight=_tight()), sort_keys=True, indent=2))
