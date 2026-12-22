"""Marked insertion checks against independent sparse ideals."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_chains_checks import _need
from .lifetime_cuts import attempt
from .lifetime_gate import Gate
from .lifetime_sparse import Demand, Profile
from .lifetime_typical_checks import _profiles


def _value(profile, order):
    d = profile.support
    seen = set()
    prev = {}
    live = peak = 0
    for e in order:
        _need(e not in seen, "duplicate")
        seen.add(e)
        live += sum(profile.steps[e])
        peak = max(peak, live)
        for side, endpoint in enumerate(e):
            i, j = side, endpoint
            line = (d.rows, d.cols)[i][j]
            k = prev.get((i, j), 0)
            _need(line[k] == e[1-i], "backward job")
            prev[i, j] = k+1
            if k+1 == len(line):
                live -= profile.fees[i][j]-profile.rest[i][j]
    _need(seen == profile.steps.keys() and live == sum(map(sum, profile.rest)), "unfinished")
    return peak


def _test(p, k, rng, st):
    base = list(range(2*len(p.steps)))
    shuffled = base.copy()
    rng.shuffle(shuffled)
    scans = (None, base, base[::-1])
    for layout in scans+((shuffled,) if len(p.steps) <= 5 else ()):
        answer = attempt(p, k, layout=layout, stats=st)
        _need(answer is not None and _value(p, answer) == k, "price")
        if k:
            _need(attempt(p, k-1, layout=layout, stats=st) is None, "cheaper feasible")
        st["decisions"] += 1+int(k > 0)


def _small():
    rng = Random(13011)
    st = Counter()
    for m, n in product(range(1, 4), repeat=2):
        pairs = list(product(range(m), range(n)))
        for mask in product((0, 1), repeat=m*n):
            try:
                d = Demand(m, n, [e for e, flag in zip(pairs, mask) if flag])
            except ValueError:
                continue
            st["supports"] += 1
            for p in _profiles(d, rng):
                st["profiles"] += 1
                _test(p, p.oracle(), rng, st)
    return dict(st)


def _gate(bits):
    g = Gate(bits)
    d = Demand(g.n, g.n, sorted(g.cells()))
    first = g.first()
    prices = {e: (1, 1) if e in first else (0, 0) for e in d.positions()}
    p = Profile(d, prices, ((0,)*g.n,)*2)
    st = Counter()
    k = 4+sum(bits)
    _need(_value(p, attempt(p, k, stats=st)) == k, "gate")
    _need(attempt(p, k-1, stats=st) is None, "better gate")
    return dict(bits=bits, peak=k, **st)


if __name__ == "__main__":
    gates = [_gate(bits) for bits in ([0], [1], [0, 0], [0, 1], [0]*5)]
    print(json.dumps(dict(small=_small(), gates=gates), sort_keys=True, indent=2))
