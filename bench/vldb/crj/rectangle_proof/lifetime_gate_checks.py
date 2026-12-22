"""Uniform first-pair prices, all-positive sparse factor products and hidden orders."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json

from .guarded_graph import MODES, fixture
from .lifetime_chains_checks import _need
from .lifetime_gate import Gate
from .lifetime_sparse import Profile
from .lifetime_sparse_factors import _compile, _Trace


def _impossible(job, budget):
    d = job[-1]
    n = len(d.rows)
    # The i-th source labels its first demand. Collapse all zero-price closures.
    cols = [0]*n
    rows = [0]*n
    for i, j in d.positions():
        first = (1 << i) if d.rows[i][0] == j else 0
        rows[i] = cols[j] = first | rows[i] | cols[j]
    depend = [0]*n
    for i, line in enumerate(d.rows):
        for owner, need in ((1 << i, rows[i]), (1 << (n+i), cols[line[0]])):
            while need:
                bit = need & -need
                depend[bit.bit_length()-1] |= owner
                need ^= bit
    full = (1 << n)-1
    reached, work = {0}, [0]
    while work:
        x = work.pop()
        pending = missing = x ^ full
        if not missing:
            raise ArithmeticError("cheaper feasible schedule")
        needed = 0
        while pending:
            bit = pending & -pending
            needed |= depend[bit.bit_length()-1]
            pending ^= bit
        if ((x | (x << n)) & needed).bit_count()+2 > budget:
            continue
        while missing:
            bit = missing & -missing
            y = x | bit
            if y not in reached:
                reached.add(y)
                work.append(y)
            missing ^= bit
    return len(reached)


def _trace(job, order, match):
    worker = _Trace(job)
    n = len(match)
    rows = [-1]*n
    cols = [-1]*n
    paid = {}
    for i, j in order:
        _need(i > cols[j] and j > rows[i], "nonincreasing partners")
        rows[i], cols[j] = j, i
        worker.pay(i, j)
        yes, a, b, trail = worker.trace[i, j]
        _need(yes and a == b == int((i, j) in match), "paid cells changed")
        if a:
            _need(trail == ((i, j, 0, 1, False), (i, j, 1, 1, False)), "wrong literal")
            paid[i, j] = trail
        else:
            _need(not trail, "nonempty log")
    _need(worker.complete() == len(worker.weights) and paid.keys() == match, "wrong count")
    _need(len(worker.engine.log) == 2*n, "unexpected event charge")
    return worker.peak, paid


def _trial(bits, mode):
    g = Gate(bits)
    k, n = len(bits), g.n
    arcs, left, right = g.factors()
    graph = fixture(arcs, [], [])[0]
    targets = dict(right)
    pairs = [(s, targets[w], 1) for s, w in left]
    _need(len(arcs) == 4*n and len(pairs) == 10*k+13 == len(targets), "input size")
    if k <= 8:
        closure = graph.closure({s for s, _, _ in pairs}, True, False)
        _need(all(t in closure[s] for s, t, _ in pairs), "literal truth mismatch")
    else:
        _need(all(graph.first(0, s) == 1 == graph.first(1, t) for s, t, _ in pairs),
              "missing two-edge path")
    job, identity = _compile(graph, pairs, mode, False)
    d = job[-1]
    match = g.first()
    _need(len(d.rows) == len(d.cols) == len(match) == n and not identity, "role collision")
    _need(match == {(i, line[0]) for i, line in enumerate(d.rows)}
          == {(line[0], j) for j, line in enumerate(d.cols)}, "not mutual firsts")
    _need(set(d.positions()) == g.cells(), "lost tag")
    by_column = ((i, j) for j, line in enumerate(d.cols) for i in line)
    answer = sum(bits)+4
    plans = ((g.schedule(), answer), (d.positions(), 2*k+4), (by_column, 2*k+7))
    record = None
    for sequence, goal in plans:
        peak, paid = _trace(job, sequence, match)
        _need(peak == goal, ("wrong peak", k, mode, peak, goal))
        if record is None:
            record = paid
        _need(record == paid, "paid receipt changed")
    digest = sha256(json.dumps(sorted(record.items()), separators=(",", ":")).encode())
    states = 0
    if mode == "Raw" and k <= 4:
        states = _impossible(job, answer-1)
        if k <= 2:
            fees = {key: (1, 1) if key in match else (0, 0) for key in d.positions()}
            full = Profile(d, fees, ((0,)*n, (0,)*n))
            _need(full.oracle() == answer, "full ideal discrepancy")
    return dict(k=k, n=n, ones=sum(bits), true=len(pairs), events=2*n,
                peak=answer, row=2*k+4, column=2*k+7,
                paid_sha256=digest.hexdigest()), states


def _metadata(bits):
    gate = Gate(bits)
    edges, left, right = gate.factors()
    rows = [[] for _ in range(gate.n)]
    cols = [[] for _ in range(gate.n)]
    for i, j in sorted(gate.cells()):
        rows[i].append(j)
        cols[j].append(i)
    bounds = [(len(line), line[0], line[-1]) for axis in (rows, cols) for line in axis]
    direct = sorted(right)
    inverse = sorted((t, w) for w, t in right)
    return (edges, left, bounds), tuple(direct+inverse)


def _masks():
    stats = Counter()
    digests = {}
    for k in range(1, 8):
        fixed, base = _metadata((0,)*k)
        changes = {}
        for pos in range(k):
            _, other = _metadata([int(j == pos) for j in range(k)])
            group = {i for i, x in enumerate(other) if x != base[i]}
            _need(len(group) == 4 and changes.keys().isdisjoint(group), "coupled rank")
            changes.update({i: (pos, other[i]) for i in group})
        for bits in product((0, 1), repeat=k):
            metadata, slots = _metadata(bits)
            expected = list(base)
            for i, (pos, val) in changes.items():
                if bits[pos]:
                    expected[i] = val
            _need(fixed == metadata and slots == tuple(expected), "visible switch leak")
            stats.update(masks=1, full_ideals=int(k <= 2), rejected=int(k <= 4))
            for mode in MODES:
                out, states = _trial(bits, mode)
                same = digests.setdefault(k, out["paid_sha256"])
                _need(same == out["paid_sha256"], "pivot digest changed")
                stats.update(orders=3, visited=states)
    return dict(stats=stats, paid=digests)


def _scale():
    k = 4095
    for ones in (0, 1, k//2, k):
        bits = [int(i < ones) for i in range(k)]
        out, _ = _trial(bits, "Raw")
        yield out


if __name__ == "__main__":
    print(json.dumps(dict(small=_masks(), large=list(_scale())), sort_keys=True, indent=2))
