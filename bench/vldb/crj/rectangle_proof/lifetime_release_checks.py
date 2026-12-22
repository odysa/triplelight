"""Independent optimal word checks for arbitrary profiles and weighted paths."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from random import Random

from .lifetime_activation import Activation
from .lifetime_activation_cases import _hub, _job
from .lifetime_release import commands, pairs, peak
from .lifetime_separable import transfer
from .lifetime_sparse import Demand, Profile
from .lifetime_sparse_factors import _Trace


def _labels():
    """Union the source sets at every vertex. The chosen label must be a member."""
    rng = Random(4)
    stats = Counter()
    for _ in range(5_000):
        n, m = rng.randint(1, 25), rng.randint(1, 25)
        x = [rng.randint(-12, 12) for _ in range(n)]
        y = [rng.randint(-12, 12) for _ in range(m)]
        limit = rng.randint(-18, 18)
        seeds = [(1 << i) if rng.getrandbits(1) else 0 for i in range(m+n)]
        top, left = seeds[:n], seeds[n:]
        bottom, right = transfer(x, y, limit, top, left)
        side = []
        for i, incoming in enumerate(left):
            for j in range(n):
                incoming = top[j] = (incoming | top[j]) if x[j]+y[i] <= limit else 0
            side.append(incoming)
        for chosen, valid in zip(bottom+right, top+side, strict=True):
            if (chosen and not (chosen & valid)) or bool(chosen) != bool(valid):
                raise ArithmeticError("wrong port")
            stats.update(ports=1, enabled=int(bool(valid)), ambiguous=int(valid.bit_count() > 1))
        stats.update(blocks=1)
    return stats

def _physical(m, n, word, values, rest):
    """Charge on the actual pair order with eager retirement and validate all dependencies."""
    rows, cols = [0]*m, [0]*n
    seen, paid = [0]*m, [0]*n
    live = high = 0
    for i, j in pairs(word):
        if (rows[i], cols[j]) != (j, i):
            raise ArithmeticError("partner order")
        rows[i] += 1
        cols[j] += 1
        x, y = values[i, j]
        seen[i] += x
        paid[j] += y
        live += x+y
        high = max(high, live)
        if rows[i] == n:
            live -= seen[i]-rest[0][i]
        if cols[j] == m:
            live -= paid[j]-rest[1][j]
    if live != sum(map(sum, rest)) or min(rows) != n or min(cols) != m:
        raise ArithmeticError("unfinished schedule")
    return high


def _obtain(m, n, points, target, stats, rest=None, *, solver=Activation):
    model = solver(m, n, points, rest)
    word = model.word(target, stats=stats)
    if not word or word.count("r") != m or word.count("c") != n:
        raise ArithmeticError("missing word")
    if peak(word, points, rest) != target or model.word(target-1) is not None:
        raise ArithmeticError("wrong price")
    return word


def _small(solver=Activation):
    stats = Counter()

    def check(m, n, values, rest):
        d = Demand(m, n, sorted(values))
        profile = Profile(d, values, rest)
        points = [(*cell, *cost) for cell, cost in values.items() if sum(cost)]
        target = profile.oracle()
        word = _obtain(m, n, points, target, stats, rest, solver=solver)
        normalized = commands(word).lower()+"rc"
        if (list(pairs(word)) != list(pairs(normalized)) or
                peak(normalized, points, rest) != target):
            raise ArithmeticError("changed schedule")
        if _physical(m, n, word, values, rest) != target:
            raise ArithmeticError("wrong actual peak")
        stats.update(profiles=1, released=len(word), zero=int(not points))

    charges = list(product(range(2), repeat=2))
    for m, n in ((2, 3), (3, 2)):
        for fees in product(charges, repeat=m*n):
            check(m, n, dict(zip(product(range(m), range(n)), fees, strict=True)),
                  ([0]*m, [0]*n))
    rng = Random(208)
    for _ in range(3_000):
        m, n = rng.randint(1, 6), rng.randint(1, 6)
        values = {}
        rest = [0]*m, [0]*n
        density = rng.randint(1, 7)
        for i, j in product(range(m), range(n)):
            x, y = (0, 0) if rng.randrange(density) else (rng.randrange(20), rng.randrange(11))
            rest[0][i] += rng.randrange(x+1)
            rest[1][j] += rng.randrange(y+1)
            values[i, j] = x, y
        check(m, n, values, rest)

    # An arbitrary release word's delayed refunds can overcharge a real schedule.
    ledger = [(0, j, 0, 1) for j in range(3)]
    if (peak("rccc", ledger) != 3 or
            _physical(1, 3, "rccc", {(0, j): (0, 1) for j in range(3)}, ([0], [0]*3)) != 1):
        raise ArithmeticError("refund distinction")
    return stats

def _summary(word):
    return dict(length=len(word), prefix=word[:24], suffix=word[-24:],
                sha256=sha256(word.encode("ascii")).hexdigest())


def _path(n, mode, solver=Activation):
    job, bag = _job(n, mode)
    row, actual = _Trace(job), _Trace(job)
    points = []
    for i, j in row.grid.positions():
        x, y = row.pay(i, j)[:2]
        if x+y:
            points.append((i, j, x, y))
    target = solver(n, n, points).exact()
    stats = Counter()
    word = _obtain(n, n, points, target, stats, solver=solver)
    for i, j in pairs(word):
        actual.pay(i, j)
    count = actual.complete()
    if (actual.peak != target or actual.trace != row.trace or
            count != row.complete() or count != sum(c for _, _, c in bag)):
        raise ArithmeticError("weighted replay")
    return dict(mode=mode, n=n, peak=target, row=row.peak, weighted=count, q=len(points),
                word=_summary(word), construction=stats)


def _large(n, mode, solver=Activation):
    stats = Counter()
    if mode == "hub":
        points, target = list(_hub(n)), 2*n-1
    else:
        diagonal = mode == "diagonal"
        points = [(i, i if diagonal else n-i-1, 1, 1) for i in range(n)]
        target = 2 if diagonal else n+1
    word = _obtain(n, n, points, target, stats, solver=solver)
    return dict(mode=mode, n=n, peak=target, q=len(points),
                word=_summary(word), construction=stats)

if __name__ == "__main__":
    report = dict(labels=_labels(), exhaustive_and_seeded=_small(),
                  paths=[_path(n, mode) for mode in ("hub", "bridge", "ring")
                         for n in (2, 3, 5, 16, 127)],
                  ledgers=[_large(32_768, "hub"), _large(4_096, "diagonal"),
                           _large(32_768, "reverse")])
    print(json.dumps(report, indent=2))
