"""Transfer the independent-copy bound to ordered, positive BFS prefix receipts."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json

from .guarded_graph import fixture
from .lifetime_arrivals import charged, factors, high_columns, order, price, warm, width
from .lifetime_chains_checks import _need
from .lifetime_scattered import Scattered
from .lifetime_shared import Allocation
from .lifetime_sparse_factors import _compile, _Trace
from .lifetime_unpriced import support


def _expected(g, bits, c, d):
    return (6*g*c+(5+2*sum(bits))*d, (7*g-2)*c+(g+2)*d)


def _fixed(g, bits, c, d, *, solve):
    n = 4*g
    high = high_columns(bits)
    events = support(g, high, mode="adjacent")
    expected = _expected(g, bits, c, d)
    goal = price(g, sum(bits), c, d)
    _need(goal == min(expected), "wrong branch")
    if solve:
        fees = []
        for i in range(n):
            first = g if i < g else 0
            fees.append(Allocation(c, 0, ((i, first),), (i,)))
            fees.append(Allocation(c, 0, ((first, i),), (), (i,)))
            j = (i+g) % n
            if charged(g, i, j):
                fees.append(Allocation(d, 0, ((i, j),), (i,)))
                fees.append(Allocation(d, 0, ((i, j),), (), (j,)))
        missing = set(product(range(n), repeat=2))-events
        model = Scattered(n, n, missing, (x for x in fees if x.size)).prices()
        _need(model.possible(goal) and not model.possible(goal-1), "solver discrepancy")
    for wrap, target in enumerate(expected):
        remaining = set(events)
        rows, cols = [-1]*n, [-1]*n
        live = peak = opened = 0
        for i, j in order(g, high, wraps=wrap):
            remaining.remove((i, j))
            _need(i > cols[j] and j > rows[i], "partner order changed")
            for previous in (rows[i], cols[j]):
                if previous < 0:
                    # Private preparation buys both endpoints, refunds one.
                    live += c
                    peak = max(peak, live+c)
                    opened += 1
            rows[i], cols[j] = j, i
            if charged(g, i, j):
                live += 2*d
            peak = max(peak, live)
            if j == (n-1 if i < 3*g else 3*g-1):
                live -= c+d*charged(g, i, (i+g) % n)
            if i == (n-1 if j < 3*g else 3*g-1):
                live -= c+d*charged(g, (j-g) % n, j)
        _need(not remaining and not live and opened == 2*n and peak == target,
              ("direct price", g, bits, peak, target))
    return dict(g=g, bits=len(bits), ones=sum(bits), c=c, d=d, peak=goal,
                real=len(events)+2*n, delayed=expected[0], low=expected[1])


def _replay(job, sequence, g, d):
    n = 4*g
    trial = _Trace(job)
    rows, cols = [-1]*(2*n), [-1]*(2*n)
    paid = {}
    for i, j in sequence:
        _need(i > cols[j] and j > rows[i], "inverted demand")
        rows[i], cols[j] = j, i
        trial.pay(i, j)
        yes, a, b, trace = trial.trace[i, j]
        ordinary = min(i, j) >= n
        amount = d*charged(g, i-n, j-n) if ordinary else 4
        events = 2*amount+2*int(ordinary and amount > 0)
        _need(yes and a == b == amount and len(trace) == events, "payment mismatch")
        if trace:
            paid[i, j] = trace
    _need(trial.complete() == len(trial.weights), "incorrect COUNT")
    _need(len(paid) == 3*n-width(g), "incorrect number of positive-length cells")
    _need(len(trial.engine.log) == 16*n+2*(d+1)*(n-width(g)), "paid event count")
    return paid, trial.peak


def _measure(g, bits, d, mode):
    edges, left, right = factors(g, bits, d)
    graph = fixture(edges, [], [])[0]
    target = dict(right)
    pairs = [(s, target[w], 1) for s, w in left]
    closure = graph.closure({s for s, t, _ in pairs}, True, False)
    _need(all(t in closure[s] for s, t, _ in pairs), "false independent closure")
    job, identity = _compile(graph, pairs, mode, False)
    _need(not identity and len(job[-1].rows) == len(job[-1].cols) == 8*g, "role collision")
    lines = job[-1]
    by_column = ((i, j) for j, col in enumerate(lines.cols) for i in col)
    sequences = [lines.positions(), by_column]
    for wrap in (False, True):
        sequences.append(warm(g, order(g, high_columns(bits), wraps=wrap)))
    reference, peaks = None, []
    for sequence in sequences:
        paid, peak = _replay(job, sequence, g, d)
        if reference is None:
            reference = paid
        _need(paid == reference, "paid pivot receipt changed")
        peaks.append(peak)
    goal = price(g, sum(bits), 4, d)
    _need(tuple(peaks[2:]) == _expected(g, bits, 4, d) and min(peaks) == goal, "BFS optimum")
    digest = sha256(json.dumps(sorted(reference.items()), separators=(",", ":")).encode())
    return dict(g=g, d=d, true=len(pairs), p_edges=len(edges), paid_sha256=digest.hexdigest(),
                ones=sum(bits), peak=goal, row=peaks[0], column=peaks[1],
                delayed=peaks[2], low=peaks[3])


def _traces():
    for g in (4, 5, 6, 7, 8, 9, 10):
        paid = set()
        for bits in product((0, 1), repeat=width(g)):
            record = _measure(g, bits, 4*(g-1), "Raw")
            if g <= 7:
                grouped = _measure(g, bits, 4*(g-1), "Group")
                _need(record == grouped, "equal roles changed a receipt")
            paid.add(record["paid_sha256"])
            yield record
        _need(len(paid) == 1, "a switch changed a paid receipt")


def _metadata(g, bits):
    edges, a, b = factors(g, bits, 1)
    slots = {}
    for reverse in (False, True):
        for u, v in sorted((v, u) if reverse else (u, v) for u, v in b):
            slots.setdefault((reverse, u), []).append(v)
    ranks = {(axis, root, i): value for (axis, root), line in slots.items()
             for i, value in enumerate(line)}
    return (edges, a), ranks


def _hidden(g):
    fixed, ranks = _metadata(g, [0]*width(g))
    varied = {}
    for i in range(width(g)):
        metadata, other = _metadata(g, [j == i for j in range(width(g))])
        _need(metadata == fixed and ranks.keys() == other.keys(), "a public charge changed")
        keys = {k for k in ranks if ranks[k] != other[k]}
        _need(len(keys) == 4 and varied.keys().isdisjoint(keys), "coupled address")
        varied.update({k: (i, other[k]) for k in keys})
    for bits in product((0, 1), repeat=width(g)):
        metadata, other = _metadata(g, bits)
        expected = ranks.copy()
        expected.update({k: x for k, (i, x) in varied.items() if bits[i]})
        _need(metadata == fixed and other == expected, "unexpected sorted address")
    return len(varied)


def _postpone(g):
    """Shift only the last g starts of row zero beyond column g."""
    high = high_columns([0]*width(g))
    for i, j in order(g, high, wraps=False):
        if i != 0 or j < 3*g:
            yield i, j
        if (i, j) == (4*g-1, g):
            for h in range(3*g, 4*g):
                yield 0, h


def _below():
    for g in range(4, 11):
        d = 4*(g-1)-1
        edges, left, right = factors(g, [0]*width(g), d)
        graph = fixture(edges, [], [])[0]
        target = dict(right)
        pairs = [(s, target[w], 1) for s, w in left]
        job, _ = _compile(graph, pairs, "Raw", False)
        _, peak = _replay(job, warm(g, _postpone(g)), g, d)
        nominal = 6*g*4+5*d
        _need(peak == nominal-1, "boundary control")
        yield dict(g=g, d=d, extrapolated=nominal, witnessed=peak)


def _all():
    stats = Counter()
    for g in range(4, 19):
        stats["variable_addresses"] += _hidden(g)
        for bits in product((0, 1), repeat=width(g)):
            for c, d in ((0, 1), (4, 4*(g-1))):
                solve = g <= 8
                _fixed(g, bits, c, d, solve=solve)
                stats.update(cases=1, budgets=2*int(solve))
    return stats


def _scale():
    g = 8192
    for count in (0, 1, width(g)-1, width(g)):
        bits = [1]*count+[0]*(width(g)-count)
        yield _fixed(g, bits, 4, 4*(g-1), solve=False)


if __name__ == "__main__":
    report = dict(arithmetic=_all(), bfs=list(_traces()), large=list(_scale()),
                  below=list(_below()))
    print(json.dumps(report, sort_keys=True, indent=2))
