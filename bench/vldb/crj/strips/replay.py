"""Rebuild capped traces using a fresh set of reference cursors per strip.

Only the offline verifier expands the entire product. Every certificate
uses the original endpoint union, including columns outside the active band.
"""
from fractions import Fraction
from itertools import groupby, islice

from ..oracle.cut import Certificate, minimum
from ..oracle.factor_trace import _factor
from ..oracle.graph import LimitExceeded, complete, pairs
from ..oracle.replay import check_trace
from ..twolabel.replay import STRATEGIES, simulate


def _model(graph, rows, cols, inverse, k, events):
    """Build actual global and per-strip cut inputs, including all omitted cells."""
    endpoints = rows.keys() | cols.keys()

    def read(keys, edges):
        nonlocal events
        data = {}
        for root in keys:
            profile = complete(root, edges, events)
            events -= profile.length
            labels = ((u, n) for u, n in profile.arrivals.items() if u not in endpoints)
            data[root] = profile, dict(islice(labels, k))
        return data

    demands, positives, full = {}, {}, {}
    if rows and cols:
        forward, reverse = graph.orient(inverse)
        source, target = read(rows, forward), read(cols, reverse)
        for s, (f, a) in source.items():
            full[s] = f.length
            for t, (r, b) in target.items():
                match = t in f.arrivals
                if match != (s in r.arrivals):
                    raise ArithmeticError("forward and reverse reachability differ")
                if match:
                    positives[s, t] = rows[s] * cols[t]
                witnesses = ((a[h], b[h]) for h in a if h in b)
                demands[s, t] = Certificate.witnesses(f.arrivals.get(t, f.length),
                                                       r.arrivals.get(s, r.length), witnesses)
    return demands, positives, full


def _replay(graph, trace, pivots, inverse, endpoints, r0, r1, i0, i1):
    """Shift reconstructed local rounds, keeping the per-root event indices local."""
    expected = simulate(graph, pivots, True, inverse, trace["strategy"], endpoints)
    for item in expected["events"] + expected["decisions"]:
        item[0] += r0
    observed = dict(v=1, strategy=trace["strategy"], plus=True, inverse=inverse, predicate_known=True,
                    zero=[], pairs=trace["pairs"][i0:i1], events=trace["events"][2*r0:2*r1],
                    decisions=trace["decisions"][i0:i1])
    check_trace(expected, observed)
    paid = {"f": {}, "r": {}}
    for _, _, _, role, root, length, _, _ in expected["events"]:
        paid[role][root] = length
    return paid["f"], paid["r"]


def assess(graph, trace, fixture, index=0, *, max_cells=65_536, max_events=500_000):
    if not isinstance(trace, dict) or not isinstance(fixture, dict):
        raise ValueError("expected one trace and one independent factor record")
    slots = trace.get("slots")
    if (type(trace.get("v")) is not int or trace["v"] != 2 or type(slots) is not int or slots < 2
            or not graph.known or trace.get("predicate_known") is not True or trace.get("plus") is not True
            or trace.get("strategy") not in STRATEGIES or type(trace.get("inverse")) is not bool
            or trace.get("zero") != [] or any(type(trace.get(x)) is not list for x in
                                              ("strips", "pairs", "events", "decisions"))):
        raise ValueError("expected a v2 bounded positive-closure trace")
    a, b = _factor(fixture, "source"), _factor(fixture, "target")
    swap = len(a) < len(b)
    if trace.get("transposed") is not swap:
        raise ValueError("expected columns on the smaller distinct side")
    rows, cols = (b, a) if swap else (a, b)
    width = slots - 1
    n = len(cols)
    terminal = trace.get("strip_retire", False)
    total = (n + width - 1) // width
    if type(terminal) is not bool or len(trace["strips"]) > total:
        raise ValueError("invalid retirement policy or strip count")
    if len(trace["pairs"]) > 4096 or len(trace["events"]) > 65_536:
        raise LimitExceeded("online_trace")
    pivots = pairs(trace["pairs"])
    if len(pivots) != len(set(pivots)):
        raise ValueError("duplicate pivot")
    if len(rows) * len(cols) > max_cells:
        raise LimitExceeded("offline_cells")
    inverse = trace["inverse"] ^ swap
    k = STRATEGIES[trace["strategy"]]
    demands, positives, full = _model(graph, rows, cols, inverse, k, max_events)
    opt = minimum(demands)
    endpoints = rows.keys() | cols.keys()
    row_order, targets = list(rows), list(cols)
    episode = truncated = peak = admissions = columns = r0 = i0 = 0
    retired = future = paid = active_copy = 0
    for strip, record in enumerate(trace["strips"]):
        if (not isinstance(record, list) or len(record) != 3 or any(type(x) is not int or x < 0 for x in record)):
            raise ValueError("invalid strip boundary")
        r1, i1, count = record
        if not (i0 < i1 <= len(pivots) and r0 < r1 <= len(trace["events"]) // 2):
            raise ValueError("strip end outside the paid event or pivot stream")
        band = targets[strip*width:(strip+1)*width]
        keys = pivots[i0:i1]
        opened = {t for _, t in keys}
        streamed = [s for s, _ in groupby(s for s, _ in keys)]
        if not opened.issubset(band) or streamed != row_order[:len(streamed)]:
            raise ValueError("pivot outside strip or reopened streamed row")
        peak = max(peak, 1 + len(opened))
        admissions += len(streamed)
        columns += len(opened)
        f, r = _replay(graph, trace, keys, inverse, endpoints, r0, r1, i0, i1)
        local = {(s, t): demands[s, t] for s in row_order for t in band}
        active_copy += sum(opt.forward[s] for s in row_order) + sum(opt.reverse[t] for t in band)
        if not all(cert.decided(f.get(s, 0), r.get(t, 0)) for (s, t), cert in local.items()):
            raise ValueError("unpaid cell in the implicit product")
        exhausted = {s for s, length in f.items() if terminal and length == full[s]}
        suffix = 0
        if exhausted:
            # A complete row certifies every remaining column without
            # charging or opening any column cursor for those cells.
            for s in exhausted:
                for t in targets[(strip+1)*width:]:
                    if not demands[s, t].decided(f[s], 0):
                        raise ValueError("uncertified terminal suffix")
                    suffix += positives.get((s, t), 0)
            row_order = [s for s in row_order if s not in exhausted]
            retired += len(exhausted)
        if count != suffix + sum(positives.get(key, 0) for key in local):
            raise ValueError("wrong weighted strip count")
        paid += count
        future += suffix
        local_opt = minimum(local).cost
        if not local_opt <= 2*(r1-r0) <= 2*local_opt:
            raise ArithmeticError("per-strip competitive bound violated")
        episode += local_opt
        truncated += sum(min(length, opt.forward[s]) for s, length in f.items())
        truncated += sum(min(length, opt.reverse[t]) for t, length in r.items())
        i0, r0 = i1, r1
    completed = len(trace["strips"])
    if completed != total and row_order:
        raise ValueError("skipped strip still has live rows")
    work = len(trace["events"])
    if i0 != len(trace["decisions"]) or i0 != len(pivots) or r0*2 != work:
        raise ValueError("unconsumed trace records")
    count = sum(positives.values())
    if count != paid:
        raise ValueError("strip counts do not partition the full product")
    if "count" in fixture and (type(fixture["count"]) is not int or fixture["count"] != count):
        raise ValueError("independent count differs")
    budget = sum(opt.reverse.values()) + len(trace["strips"]) * sum(opt.forward.values())
    if not (max(opt.cost, episode) <= work <= 2 * min(episode, truncated)
            and max(episode, truncated) <= active_copy <= budget and peak <= slots):
        raise ArithmeticError("global competitive or residency bound violated")
    return dict(batch=index, strategy=trace["strategy"], inverse=trace["inverse"], transposed=swap,
                slots=slots, strips=total, peak_cursors=peak, strip_retire=terminal,
                completed_strips=completed, skipped_strips=total-completed, retired_rows=retired,
                future_answers=future, active_copy=active_copy,
                row_admissions=admissions, column_admissions=columns, sources=len(a), targets=len(b),
                demands=len(demands), rows=sum(a.values())*sum(b.values()), pivots=i0, matches=count,
                work=work, opt=opt.cost, strip_opt=episode, truncated=truncated, bound=2*budget,
                ratio=str(Fraction(work, opt.cost)) if opt.cost else None)
