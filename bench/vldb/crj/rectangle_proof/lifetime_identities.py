"""Terminal policy for literal star products with sorted identity omissions."""
from collections import Counter
from itertools import product
import json
from math import isqrt
from random import Random

from .lifetime_sparse import Demand, Profile, run
from .lifetime_identity_game import local


def root(value, last_row, last_col):
    """Sign of (S−T) − (2−sqrt(2)) (b−a), without floating arithmetic."""
    v = last_col-last_row
    u = value-2*v
    if not v:
        return u
    if v > 0:
        return -1 if u < 0 and u*u > 2*v*v else 1
    return 1 if u > 0 and u*u > 2*v*v else -1


def choose(demand):
    """One exposed clock is ignored in shadow. Two opposite final clocks stay."""
    rows, cols = demand.rows, demand.cols
    risk = [(t, k) for t, side in enumerate((rows, cols)) for k in demand.exposed(side)]
    if len(risk) == 1:
        return risk[0]
    if risk:
        m, n = len(rows), len(cols)
        if (risk != [(0, m-1), (1, n-1)] or min(m, n) < 2
                or any(line[-1] != n-1 for line in rows[:-1])
                or any(line[-1] != m-1 for line in cols[:-1])):
            raise ValueError("unprotected sparse shape")
    return None


def _verify(profile):
    d = profile.support
    m, n = len(d.rows), len(d.cols)
    skip = choose(d)
    label = "charged"
    exposed = len(d.exposed(d.rows))+len(d.exposed(d.cols))
    if skip:
        label = "skip"
    elif exposed:
        label = "corner"
    p = profile.oracle()
    lifted = profile.lifted()
    stats = Counter(profiles=1, opt=p)
    tuned = False

    def audit(x, y, a, b, s, t, price):
        stats["arms"] += 1
        u, v = lifted.rows[x][y], lifted.columns[y][x]
        floor = u+v+min(a-u+s, b-v+t)
        if (x == m-1 and y == n-1 or a+b+s+t != price or floor > p
                or (price-floor)**2 > (2 if tuned else 4)*p*p):
            raise ArithmeticError(("release lower bound", profile.steps, x, y, price, floor, p))
        stats["lower_tight"] += int(p == floor)

    for tie in (0, 1):
        s = run(d, profile.pay, tie, bypass=skip, audit=audit if label == "corner" else None)
        if label == "corner":
            tuned = True
            alternate = run(d, profile.pay, tie, audit=audit, score=root)
            if (alternate["actual"]-p)**2 > 2*p*p:
                raise ArithmeticError("weighted arm price")
            stats.update(weighted=alternate["actual"], win=int(alternate["actual"] < s["actual"]),
                         loss=int(alternate["actual"] > s["actual"]))
            tuned = False
        regular = run(d, profile.pay, tie)
        clipped = run(d, profile.pay, tie, clip=True)
        stats.update(peak=s["actual"], plain=regular["actual"], clipped=clipped["actual"],
                     better=int(s["actual"] < regular["actual"]),
                     worse=int(s["actual"] > regular["actual"]))
        if s["actual"] > 3*p:
            raise ArithmeticError("identity policy")
        if label == "corner" and s["actual"] != clipped["actual"]:
            raise ArithmeticError("corner clip changed price")
        if label != "corner" and s["shadow_peak"] > 2*p:
            raise ArithmeticError("invalid bypass")
    return label, stats


def _small():
    counts = {k: Counter() for k in ("charged", "corner", "skip")}
    rng = Random(13690)
    grids = [tuple(i for i in range(6) if mask >> i & 1)
             for mask in range(1, 64) if mask.bit_count() > 1]
    for a, b in product(grids, repeat=2):
        cells = [(i, j) for i in range(len(a)) for j in range(len(b)) if a[i] != b[j]]
        d = Demand(len(a), len(b), cells)
        for repetition in range(3):
            entries = {cell: (rng.randrange(32), rng.randrange(32)) for cell in cells}
            rest = ([0]*len(a), [0]*len(b))
            if repetition:
                prices = Profile(d, entries, rest)
                for side, fees in zip(rest, prices.fees, strict=True):
                    for i, amount in enumerate(fees):
                        side[i] = rng.randrange(amount+1)
            key, values = _verify(Profile(d, entries, rest))
            counts[key].update(values)
    return counts


def _rim():
    stats = Counter()
    rng = Random(53018)
    for m, n in product(range(2, 5), repeat=2):
        middle = list(product(range(m-1), range(n-1)))
        fixed = {(m-1, j) for j in range(n-1)} | {(i, n-1) for i in range(m-1)}
        for mask in range(1 << len(middle)):
            cells = sorted(fixed | {pair for k, pair in enumerate(middle) if mask >> k & 1})
            d = Demand(m, n, cells)
            values = {c: (rng.randrange(10), rng.randrange(10)) for c in cells}
            key, totals = _verify(Profile(d, values, ((0,)*m, (0,)*n)))
            if key != "corner":
                raise ArithmeticError("unexpected exposure")
            stats.update(totals)
    return stats


def _trap(n):
    d = Demand(2, n, [(i, j) for i in range(2) for j in range(n-i)])
    steps = {(i, j): (0, int(i == 0 and j != 0)) for i, j in d.positions()}
    steps[1, 0] = n-2, 0
    steps[0, n-1] = 0, n-1
    profile = Profile(d, steps, ((0, 0), (0,)*n))
    if n < 64 and profile.oracle() != n-1:
        raise ArithmeticError("trap oracle")
    record = dict(offline=n-1, actual=3*n-5)
    for clip, tie in product((False, True), (0, 1)):
        stats = run(d, profile.pay, tie, clip=clip)
        if stats["actual"] != record["actual"]:
            raise ArithmeticError("trap order")
    return record


def _opposed(K):
    prices = {}
    for numerator, denominator in ((0, 1), (1, 3), (1, 2), (1, 1), (None, None)):
        if numerator is None:
            score = root
            ratio = "root"
            amount = isqrt(2*K*K)-K
        else:
            def score(s, a, b):
                return denominator*s-(denominator-numerator)*(b-a)

            ratio = str(numerator)+"/"+str(denominator)
            amount = numerator*K//denominator
        for high in (False, True):
            if high:
                extra = amount+2
                m, n = 4, 3
                steps = {(2, 0): (extra, K), (0, 1): (0, 1),
                         (0, 2): (0, K), (1, 1): (0, K)}
                price, peak = K+extra+1, 3*K+extra+1
            else:
                if amount < 2:
                    continue
                m, n = 2, amount+2
                steps = {(1, 0): (K, 0), (0, n-1): (0, K+1)}
                steps.update({(0, j): (0, 1) for j in range(1, n-1)})
                price, peak = K+1, 2*K+amount+1
            rim = Demand(m, n, ((i, j) for i in range(m) for j in range(n-int(i == m-1))))
            p = Profile(rim, {c: steps.get(c, (0, 0)) for c in rim.positions()}, ((0,)*m, (0,)*n))
            if (K <= 32 or high) and p.oracle() != price:
                raise ArithmeticError(("counter-arm oracle", K, high))
            for tie in (0, 1):
                if run(rim, p.pay, tie, score=score)["actual"] != peak:
                    raise ArithmeticError(("counter-arm payment", K, high, ratio))
            key = ("column-" if high else "row-")+ratio
            prices[key] = dict(offline=price, policy=peak)
    return prices



def _ring(n, variant):
    from .guarded_graph import fixture
    from .lifetime_sparse_factors import _Trace, _compile

    graph = fixture(((i+1, (i+1) % n+1) for i in range(n)), [], [])[0]
    terms = list(range(1, n+1))
    left, right = terms[:n-int(variant == "column")], terms[:n-int(variant == "row")]
    pairs = [(u, v, u*v) for u, v in product(left, right)]
    job, identity = _compile(graph, pairs, "Raw", True)
    base = _Trace(job)
    d = base.grid
    for i, j in d.positions():
        base.pay(i, j)
    truth = sum(left)*sum(right)
    if base.complete()+identity != truth:
        raise ArithmeticError("ring identity")
    data = dict(identity=identity, count=truth, row=base.peak, events=len(base.engine.log))
    for name in ("plain", "chosen"):
        for tie in (0, 1):
            trial = _Trace(job)
            skip = None if name == "plain" else choose(d)
            score = root if name == "chosen" and variant == "corner" else None
            account = run(d, trial.pay, tie, bypass=skip, score=score)
            if (trial.complete()+identity != truth or trial.trace != base.trace
                    or account["actual"] != trial.peak):
                raise ArithmeticError("changed ring payment")
            data[f"{name}_{tie}"] = trial.peak
    return data


if __name__ == "__main__":
    print(json.dumps(dict(sorted_terms=_small(), rim=_rim(),
                          rings={f"{v}-{n}": _ring(n, v)
                                 for v in ("corner", "row", "column") for n in (5, 17, 63, 127)},
                          opposed={k: _opposed(k) for k in (8, 32, 32768)},
                          game={k: local(k, root) for k in (8, 32, 32768)},
                          trap={n: _trap(n) for n in (4, 5, 8, 32, 127, 32768)}),
                     sort_keys=True, indent=2))
