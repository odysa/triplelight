"""Verify actual paired pivot traces against the complete original product.

Keep the independent terminal calculation separate from the dynamic algorithm.
A pair with both labels in common belongs in two singleton products and one
correction product. A direct witness contributes only outside that union.
"""

from collections import Counter
from fractions import Fraction

from ..oracle.graph import Cursor, LimitExceeded, pairs
from ..oracle.rectangle import weights
from ..oracle.replay import check_trace, verdict
from .comparator import optimum, tight_matching


STRATEGIES = {"paired": 0, "hub": 1, "two": 2}


def _factor(obj, role):
    ids = obj[role + "_ids"]
    if not isinstance(ids, list):
        raise ValueError("expected a list of distinct IDs")
    counts = obj.get(role + "_weights", [1] * len(ids))
    if not isinstance(counts, list) or len(counts) != len(ids):
        raise ValueError("expected one weight per ID")
    result = dict(zip(ids, counts))
    if len(result) != len(ids):
        raise ValueError("duplicate factor ID")
    return weights(result)


def simulate(graph, pivots, plus, inverse, strategy, endpoints, *, max_events=65_536):
    """Rebuild v1 decisions, including the second event of a decisive round."""
    k = STRATEGIES[strategy]
    forward, reverse = graph.orient(inverse)
    cursors = {}
    labels = {}
    zero, decisions, events = [], [], []
    rounds = 0
    for s, t in pivots:
        free = graph.free(s, t, plus)
        if free is not None:
            zero.append([s, t, free])
            continue
        for role, root, edges in (("f", s, forward), ("r", t, reverse)):
            key = role, root
            if key not in cursors:
                cursors[key] = Cursor(root, edges)
                labels[key] = set()
        f, r = cursors["f", s], cursors["r", t]
        while True:
            met = not labels["f", s].isdisjoint(labels["r", t])
            known = verdict(f, r, met)
            if known is not None:
                reason, answer = known
                decisions.append([rounds, s, t, "hub" if reason == "meet" else reason, answer])
                break
            if len(events) + 2 > max_events:
                raise LimitExceeded("online_events")
            rounds += 1
            for role, cursor in (("f", f), ("r", r)):
                v = cursor.step()
                events.append([rounds, s, t, role, cursor.root, cursor.length, v, cursor.done])
                seen = labels[role, cursor.root]
                if v is not None and len(seen) < k and v not in endpoints:
                    seen.add(v)
    initial = [[0, s, t, "zero", yes] for s, t, yes in zero]
    return dict(v=1, strategy=strategy, plus=plus, inverse=inverse, predicate_known=graph.known,
                pairs=[list(p) for p in pivots], zero=zero, events=events, decisions=initial + decisions)


def _coverage(graph, left, right, trace, k):
    identities = set() if trace["plus"] else left.keys() & right.keys()
    if not graph.known:
        return sum(left[u] * right[u] for u in identities & graph.nodes)
    points = {(v, v) for v in identities}
    live = {"f": set(left), "r": set(right)}
    labels = {"f": {v: set() for v in left}, "r": {v: set() for v in right}}
    for _, _, _, role, root, _, v, done in trace["events"]:
        if done:
            live[role].remove(root)
        if v is None:
            continue
        s, t = (root, v) if role == "f" else (v, root)
        if s in left and t in right:
            points.add((s, t))
        seen = labels[role][root]
        if len(seen) < k and v not in left and v not in right:
            seen.add(v)

    def totals(role, factor):
        weighted, unfinished = Counter(), Counter()
        for u, seen in labels[role].items():
            keys = list(seen)
            if len(seen) == 2:
                keys.append(tuple(sorted(seen)))
            for key in keys:
                weighted[key] += factor[u]
                unfinished[key] += u in live[role]
        return weighted, unfinished

    def union(a, b):
        return sum((-1 if isinstance(v, tuple) else 1) * w * b[v] for v, w in a.items())

    a, rows = totals("f", left)
    b, cols = totals("r", right)
    count = union(a, b)
    covered = union(rows, cols)
    for s, t in points:
        if labels["f"][s].isdisjoint(labels["r"][t]):
            if s != t or s in graph.nodes:
                count += left[s] * right[t]
            covered += s in live["f"] and t in live["r"]
    if covered != len(live["f"]) * len(live["r"]):
        raise ValueError("incomplete certificates for unexhausted roots")
    return count


def assess(graph, trace, fixture, index, *, matching=False):
    if not isinstance(trace, dict) or not isinstance(fixture, dict):
        raise ValueError("expected one pivot trace and one independent factor record")
    strategy = trace.get("strategy")
    if strategy not in STRATEGIES or any(type(trace.get(k)) is not bool for k in ("plus", "inverse")):
        raise ValueError("expected paired, hub or two strategy and Boolean flags")
    k = STRATEGIES[strategy]
    plus, inverse = trace["plus"], trace["inverse"]
    left, right = _factor(fixture, "source"), _factor(fixture, "target")
    pivots = pairs(trace.get("pairs"))
    if any(s not in left or t not in right for s, t in pivots):
        raise ValueError("pivot absent from original product")
    if len(set(pivots)) != len(pivots):
        raise ValueError("pivot trace must use distinct keys")
    if len(pivots) > 4096:
        raise LimitExceeded("distinct_pairs")
    if matching:
        warm = [(s, t) for s, t in zip(left, right) if graph.free(s, t, plus) is None]
        if pivots[:len(warm)] != warm:
            raise ValueError("missing matching prefix")
    rebuilt = simulate(graph, pivots, plus, inverse, strategy, left.keys() | right.keys())
    check_trace(rebuilt, trace)
    count = _coverage(graph, left, right, rebuilt, k)
    if "count" in fixture and (type(fixture["count"]) is not int or fixture["count"] != count):
        raise ValueError("weighted count differs from expected value")
    work = len(rebuilt["events"])
    metrics = dict(batch=index, strategy=strategy, plus=plus, inverse=inverse, sources=len(left),
                   targets=len(right), rows=sum(left.values()) * sum(right.values()),
                   demands=len(left) * len(right), pivots=len(pivots), matches=count, work=work)
    if tight_matching(graph, left, right, rebuilt, k):
        return dict(metrics, opt=work, ratio="1" if work else None, matching_certificate=True)
    try:
        opt = optimum(graph, left, right, plus, inverse, k)
    except LimitExceeded as exc:
        return dict(metrics, opt=None, ratio=None, oracle_skip=str(exc))
    if not opt <= work <= 2 * opt:
        raise ArithmeticError("factor cost bound violated")
    return dict(metrics, opt=opt, ratio=str(Fraction(work, opt)) if opt else None)
