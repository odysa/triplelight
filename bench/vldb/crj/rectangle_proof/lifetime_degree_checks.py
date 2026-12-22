"""Independent checks of the degree boundary for retained arrival peaks."""
from collections import Counter
from itertools import combinations, permutations, product
from random import Random
import json

from .guarded_graph import MODES, fixture
from .lifetime_channel_checks import separation
from .lifetime_chains_checks import _need
from .lifetime_gate import hub
from .lifetime_gate_checks import _trace
from .lifetime_sparse import Demand, Profile
from .lifetime_sparse_factors import _compile
from .lifetime_degree import Transfer, thin, pairs


def _value(d, order, starts):
    a, b = [0]*len(d.rows), [0]*len(d.cols)
    first = []
    count = live = peak = 0
    for i, j in order:
        _need(d.rows[i][a[i]] == j and d.cols[j][b[j]] == i, "wrong incidence")
        if a[i] == 0 or b[j] == 0:
            _need(a[i] == b[j] == 0, "purchase changed")
            live += 2
            peak = max(peak, live)
        a[i] += 1
        b[j] += 1
        live -= int(a[i] == len(d.rows[i]))+int(b[j] == len(d.cols[j]))
        count += 1
        if (i, j) in starts:
            first.append(starts[i, j])
    _need(live == 0 and count == sum(map(len, d.rows)), "incomplete")
    _need(sorted(first) == list(range(len(starts))), "lost sender")
    return peak, tuple(first)


def _all_thin():
    _need(thin(Demand(0, 0, ())) == (0, []), "empty")
    counts = Counter()
    for n in range(1, 5):
        possible = list(product(range(n), repeat=2))
        for mask in range(1 << len(possible)):
            if not n <= mask.bit_count() <= 2*n:
                continue
            cells = [p for i, p in enumerate(possible) if mask & (1 << i)]
            try:
                d = Demand(n, n, cells)
                match = set(pairs(d))
            except ValueError:
                continue
            if any(len(line) > 2 for line in d.rows+d.cols):
                continue
            ans, order = thin(d)
            fees = {p: ((1, 1) if p in match else (0, 0)) for p in cells}
            full = Profile(d, fees, ((0,)*n,)*2)
            _need(full.oracle() == ans == _value(d, order, {})[0], "degree two")
            counts[ans] += 1
    return dict(counts)


def _arbitrary(d, rng):
    a, b = [0]*len(d.rows), [0]*len(d.cols)
    available = pairs(d)
    while available:
        k = rng.randrange(len(available))
        available[k], available[-1] = available[-1], available[k]
        i, j = available.pop()
        yield i, j
        a[i] += 1
        b[j] += 1
        if a[i] < len(d.rows[i]):
            h = d.rows[i][a[i]]
            if d.cols[h][b[h]] == i:
                available.append((i, h))
        if b[j] < len(d.cols[j]):
            h = d.cols[j][b[j]]
            if d.rows[h][a[h]] == j:
                available.append((h, j))


def _check(n, edges, stats, rng):
    p = Transfer(n, edges)
    d = Demand(p.n, p.n, sorted(p.cells()))
    _need(set(pairs(d)) == p.first(), "mismatched activations")
    _need(max(len(line) for line in d.rows+d.cols) == 3, "wrong degree")
    _need(p.n == 3*p.tokens+p.paths and len(p.cells()) == 7*p.tokens+p.paths, "size")
    intro = p.introductions()
    for order in permutations(range(n)):
        peak, seen = _value(d, p.schedule(order), intro)
        _need(seen == order and peak//p.block == separation(edges, seen)+1, "projection")
        stats["upper_orders"] += 1
    for order in (_arbitrary(d, rng), d.positions(),
                  ((i, j) for j, line in enumerate(d.cols) for i in line)):
        peak, seen = _value(d, order, intro)
        _need(peak//p.block >= separation(edges, seen)+1, "lower")
        stats["other_orders"] += 1
    stats["graphs"] += 1


def _graphs():
    rng = Random(6603)
    counts = Counter()
    for n in range(1, 5):
        edges = list(combinations(range(n), 2))
        for mask in range(1 << len(edges)):
            _check(n, [e for k, e in enumerate(edges) if mask & (1 << k)], counts, rng)
    return dict(counts)


def _rdf(n, edges, modes):
    p = Transfer(n, edges)
    requested = p.cells()
    arcs, left, right = hub(p.n, requested)
    targets = dict(right)
    jobs = [(s, targets[w], 1) for s, w in left]
    graph = fixture(arcs, [], [])[0]
    _need(len(left) == len(right) == len(requested), "lost incidence")
    _need(all(graph.first(0, s) == 1 == graph.first(1, t) for s, t, _ in jobs), "truth")
    pi = tuple(range(n))
    width = separation(edges, pi)
    match = p.first()
    reference = None
    for mode in modes:
        job, identity = _compile(graph, jobs, mode, False)
        _need(not identity and set(job[-1].positions()) == requested, "role alias")
        peak, paid = _trace(job, p.schedule(pi), match)
        _need(peak//p.block == width+1, "bad peak")
        broad, other = _trace(job, job[-1].positions(), match)
        record = peak, broad, other
        _need(paid == other and reference in (None, record), "changed payment")
        reference = record
    return dict(vertices=n, edges=len(edges), modes=len(modes), width=width, block=p.block,
                axis=p.n, true=len(jobs), events=2*p.n, constructive=peak, row=broad)


if __name__ == "__main__":
    runs = [_rdf(1, [], MODES), _rdf(2, [(0, 1)], MODES),
            _rdf(3, list(combinations(range(3), 2)), MODES),
            _rdf(4, list(combinations(range(4), 2)), ("Raw",))]
    print(json.dumps(dict(thin=_all_thin(), transfer=_graphs(), rdf=runs),
                     sort_keys=True, indent=2))
