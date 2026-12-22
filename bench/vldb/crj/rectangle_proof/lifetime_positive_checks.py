"""Verify every charged discovery and the induced primary graph."""
from collections import Counter
from itertools import permutations
import json

from .guarded_graph import MODES, fixture
from .lifetime_chains_checks import _need
from .lifetime_cut_checks import _value
from .lifetime_interval_checks import _width
from .lifetime_intervals import Intervals, layout
from .lifetime_positive import Positive
from .lifetime_sparse_factors import _compile, _Trace


def _primary_graph(model):
    rep = Intervals(model.profile)
    groups = dict(zip(rep.cells, rep.bought))
    ports = []
    for side, count in enumerate((2*model.n, model.n)):
        for v in range(count):
            start, _ = model.tasks["open", side, v]
            labels = groups[start]
            _need(len(labels) == 2 and all(rep.amounts[x] == 5 for x in labels), "opener")
            ports.append(labels[side])
    internal = [sum(1 << i for i, x in enumerate(ports) if rep.incoming[y] >> x & 1)
                for y in ports]
    right = 2*model.n
    expected = [0]*len(ports)
    for u, v in model.wings[0]:
        expected[right+v] |= 1 << u
    for u, v in model.wings[1]:
        expected[v] |= 1 << (right+u)
    _need(internal == expected, "spurious or missing reachability")
    return internal


def _trial(model, schedules, modes, st):
    links, left, right = model.factors
    graph = fixture(links, [], [])[0]
    target = dict(right)
    pairs = [(s, target[w], 1) for s, w in left]
    p = model.profile
    _need(len(links) == len(set(links)), "duplicate")
    _need(len(pairs) == len(target) == len(p.steps), "tag collision")
    history = None
    for mode in modes:
        job, free = _compile(graph, pairs, mode, False)
        _need(not free and job[-1].rows == p.support.rows and job[-1].cols == p.support.cols,
              "changed support")
        for order, expected in schedules:
            reader = _Trace(job)
            for e in order:
                fees = reader.pay(*e)
                _need(fees[:2] == p.steps[e] and reader.trace[e][0], "payment")
            _need(reader.complete() == len(p.steps) and reader.peak == expected, "trial")
            _need(reader.engine.s["ends"] == 0, "end event")
            _need(history in (None, reader.trace), "history")
            history = reader.trace
            st["tapes"] += 1
            st["paid"] += len(reader.engine.log)
            st["requests"] += len(p.steps)


def _shape(n, arcs, stats, *, replay):
    model = Positive(n, arcs)
    prof = model.profile
    count = sum(map(len, model.wings))
    _need(len(prof.steps) == 9*n+8*count, "demand size")
    _need(sum(map(sum, prof.fees)) == 30*n+10*count, "event size")
    _need(max(len(line) for line in prof.support.rows+prof.support.cols) == 3, "degree")
    graph = _primary_graph(model)
    stats["shapes"] += 1
    if replay:
        width, pi = min((_width(arcs, p), p) for p in permutations(range(n)))
        k, _ = layout(graph, [1]*len(graph))
        _need(k == width+2, "wrong directional width")
        orders = []
        for order in (pi, pi[::-1]):
            schedule = list(model.schedule(order))
            peak = _value(prof, schedule)
            _need(peak == 5*(_width(arcs, order)+3), "grouped schedule")
            orders.append((schedule, peak))
        sweep = list(prof.support.positions())
        orders.append((sweep, _value(prof, sweep)))
        _trial(model, orders, MODES, stats)
        stats["solved"] += 1


def _small():
    stats = Counter()
    for n in range(1, 5):
        edges = list(permutations(range(n), 2))
        for mask in range(1 << len(edges)):
            arcs = [e for k, e in enumerate(edges) if mask >> k & 1]
            _shape(n, arcs, stats, replay=n <= 3 or mask % 65 == 0)
    return dict(stats)


if __name__ == "__main__":
    print(json.dumps(_small(), sort_keys=True, indent=2))
