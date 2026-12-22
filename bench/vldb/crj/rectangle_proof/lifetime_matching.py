"""Omitted perfect matchings in the nominal head-pair allocation model."""
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations
import json

from .lifetime_monge import Monge
from .lifetime_release import peak


def _axis(n, seed, keep, ticket, t):
    return (n+1)*seed+(t-1)*keep+(t+1)*ticket


def extremes(n, seed, keep, ticket):
    """Minimum and maximum optimal variable costs over all omission permutations."""
    if n < 1 or not 0 <= keep <= seed or ticket < 0:
        raise ValueError("invalid matching parameters")
    upper = _axis(n, seed, keep, ticket, n)
    if n == 1:
        return upper, upper, 1

    def trial(t):
        mixed = 2*n*seed+t*(ticket-seed+keep)
        if t == 1:
            mixed = max(mixed, 2*n*seed+2*(ticket-seed+keep))
        return max(_axis(n, seed, keep, ticket, t), mixed)

    t = min({1, n-1, max(1, n-2)}, key=lambda u: (trial(u), u))
    return trial(t), upper, t


def _ledger(omitted, seed, ticket):
    n = len(omitted)
    points = []
    for i, match in enumerate(omitted):
        for j in (range(n) if not i else sorted({0, match})):
            x = ticket*(match == j) + seed*(j == 0)
            y = ticket*(match == j) + seed*(i == 0)
            if x+y:
                points.append((i, j, x, y))
    return points

def _trial(n, seed, keep, ticket):
    lo, hi, t = extremes(n, seed, keep, ticket)
    word = "r"*t+"c"*t+"rc"*(n-t)
    rest = [keep]*n, [keep]*n
    stats = Counter()
    by_perm = {}
    for mask in permutations(range(n)):
        points = _ledger(mask, seed, ticket)
        d = Monge(n, n, points, rest)
        best = d.exact()
        upper = peak(word, points, rest)
        crossing = max(sum(x >= j for x in mask[:j]) for j in range(n+1))
        if not lo <= best <= upper <= lo+2*ticket*crossing or best > hi:
            raise ArithmeticError(("envelope", mask, seed, keep, ticket, lo, hi, best, upper))
        if peak("r"*n+"c"*n, points, rest) != hi:
            raise ArithmeticError("one-sided extreme")
        here, there = tuple(range(n)), tuple(reversed(range(n)))
        if (mask == here and best != lo) or (mask == there and best != hi):
            raise ArithmeticError(("extreme", mask, seed, keep, ticket, lo, hi, best))
        by_perm[mask] = best
        stats.update(permutations=1, hit=int(upper == best), loss=upper-best)
    for mask, best in by_perm.items():
        for j in range(n-1):
            if mask[j] < mask[j+1]:
                worse = mask[:j]+(mask[j+1], mask[j])+mask[j+2:]
                if not best <= by_perm[worse] <= best+2*ticket:
                    raise ArithmeticError("adjacent inversion")
                stats["swaps"] += 1
    return stats

def _words(n):
    for positions in combinations(range(2*n), n):
        yield "".join("r" if i in positions else "c" for i in range(2*n))


def _unit(mask, word):
    """Bottleneck by explicit opening and closing of omission labels."""
    i = j = high = 0
    active = set()
    for move in word:
        if move == "r":
            name = mask[i]
            i += 1
        else:
            name = j
            j += 1
        active.symmetric_difference_update((name,))
        high = max(high, len(active))
    return high+1


def _shift(word, n):
    size = 2*((n+1)//2)-1
    shift = word[:size].count("c")
    return tuple((i+shift) % size if i < size else i for i in range(n))

def _minimax(n):
    side = (n+1)//2
    target = Fraction(2*side, side+1)
    patterns = list(permutations(range(n)))
    proposals = list(_words(n))
    worst = {word: Fraction(1) for word in proposals}
    best = {}
    for mask in patterns:
        prices = [_unit(mask, word) for word in proposals]
        opt = min(prices)
        if opt != Monge(n, n, _ledger(mask, 0, 1)).exact():
            raise ArithmeticError("direct open-label price")
        best[mask] = opt
        for word, price in zip(proposals, prices, strict=True):
            worst[word] = max(worst[word], Fraction(price, opt))
    for word in proposals:
        mask = _shift(word, n)
        if Fraction(_unit(mask, word), best[mask]) < target:
            raise ArithmeticError("shift lower bound")
    if worst["rc"*n] != target or min(worst.values()) != target:
        raise ArithmeticError("minimax")
    return dict(side=n, permutations=len(patterns), words=len(proposals),
                prices=len(patterns)*len(proposals), ratio=str(target),
                minimizing=sum(bound == target for bound in worst.values()))


def _archive(n, omitted, keep, fixed):
    seed, ticket = 2192+keep, 5440
    lo, hi, t = extremes(n, seed, keep, ticket)
    points = _ledger(omitted, seed, ticket)
    rest = [keep]*n, [keep]*n
    cost = Monge(n, n, points, rest).exact()
    actual = peak("r"*t+"c"*t+"rc"*(n-t), points, rest)
    return dict(side=n, retained=keep, worst=fixed+hi, fixed=fixed,
                best=fixed+lo, optimum=fixed+cost, diagonal_policy=fixed+actual)

def _duel(n, exhaustive):
    """Two opposite shifts, checked at every central cut and possible next move."""
    k = (n-1)//3
    plus = tuple((r+k) % n for r in range(n))
    minus = tuple((r-k) % n for r in range(n))
    for mask in (plus, minus):
        opt = Monge(n, n, _ledger(mask, 0, 1)).exact()
        if opt != k+2:
            raise ArithmeticError("rotation optimum")
    for i in range(n+1):
        j = n-i
        a = len(set(plus[:i]) ^ set(range(j)))
        b = len(set(minus[:i]) ^ set(range(j)))
        if a+b < 4*k:
            raise ArithmeticError("central cut")
        if a+b == 4*k and (not (i < n and j < n) or plus[i] < j or plus[j] < i):
            raise ArithmeticError("upcoming opening")

    def total(word):
        return _unit(plus, word)+_unit(minus, word)

    value = 4*k+3
    if total("rc"*n) != value or total("cr"*n) != value:
        raise ArithmeticError("alternating play")
    words = 0
    if exhaustive:
        for word in _words(n):
            words += 1
            if total(word) < value:
                raise ArithmeticError("duel")
    return dict(side=n, shift=k, price=k+2, ratio=str(Fraction(value, 2*(k+2))),
                words=words, cuts=n+1)

def _cases():
    stats = Counter()
    for n in range(1, 6):
        for seed in range(4):
            for keep in range(seed+1):
                for ticket in range(5):
                    stats.update(_trial(n, seed, keep, ticket))
    calibrated = {}
    for n in range(6, 9):
        for keep in (0, 3216):
            calibrated[n, keep] = _trial(n, 2192+keep, keep, 5440)
    controls = [_archive(4, [2, 3, 1, 0], 0, 71014),
                _archive(8, [0, 1, 2, 5, 7, 6, 4, 3], 0, 78958),
                _archive(32, list(range(32)), 0, 189342),
                _archive(32, list(range(32)), 3216, 282774)]
    if [row["optimum"] for row in controls] != [103734, 120526, 336126, 635382]:
        raise ArithmeticError("archived profile")
    return dict(small=stats, archive=controls,
                measured_parameters=[dict(n=n, keep=k, **s) for (n, k), s in calibrated.items()],
                fixed_orders=[_minimax(n) for n in range(1, 7)],
                mirror=[_duel(n, n <= 10) for n in [*range(4, 11), 31, 64, 127, 512]])


if __name__ == "__main__":
    print(json.dumps(_cases(), indent=2))
