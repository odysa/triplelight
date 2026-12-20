"""Certify an entire factor product from a private trace of explicit pivots."""
from collections import Counter
from fractions import Fraction

from .graph import LimitExceeded, identifier, pairs
from .rectangle import weights
from .rectangle_cut import minimum_rectangle
from .replay import check_trace, simulate


def _factor(fixture, role):
    ids = fixture[role + "_ids"]
    if not isinstance(ids, list):
        raise ValueError("expected ordered distinct factor IDs")
    counts = fixture.get(role + "_weights", [1] * len(ids))
    if not isinstance(counts, list) or len(counts) != len(ids):
        raise ValueError("expected exactly one weight per ID")
    result = {identifier(v): count for v, count in zip(ids, counts)}
    if len(result) != len(ids):
        raise ValueError("duplicate factor ID")
    return weights(result)


def _coverage(graph, left, right, trace):
    """Require every unexhausted pair to have direct, identity or shared-label proof."""
    identities = set() if trace["plus"] else left.keys() & right.keys()
    if not graph.known:
        return sum(left[u] * right[u] for u in identities & graph.nodes)
    endpoints = left.keys() | right.keys()
    points = {(v, v) for v in identities}
    labels = {"f": {}, "r": {}}
    live = {"f": set(left), "r": set(right)}
    for _, _, _, role, root, _, v, done in trace["events"]:
        if done:
            live[role].remove(root)
        if v is None:
            continue
        s, t = (root, v) if role == "f" else (v, root)
        if s in left and t in right:
            points.add((s, t))
        if trace["strategy"] == "hub" and v not in endpoints:
            labels[role].setdefault(root, v)

    def masses(role, factor):
        total, unfinished = Counter(), Counter()
        for root, label in labels[role].items():
            total[label] += factor[root]
            unfinished[label] += root in live[role]
        return total, unfinished

    a, rows = masses("f", left)
    b, cols = masses("r", right)
    count = sum(a[h] * b[h] for h in a)
    covered = sum(rows[h] * cols[h] for h in rows)
    for s, t in points:
        if s in labels["f"] and labels["f"][s] == labels["r"].get(t):
            continue  # The point was counted in the disjoint products.
        if s != t or s in graph.nodes:
            count += left[s] * right[t]
        covered += s in live["f"] and t in live["r"]
    if covered != len(live["f"]) * len(live["r"]):
        raise ValueError("incomplete evidence for implicit factor cells")
    return count


def assess_factor(graph, batch, fixture, index):
    if not isinstance(fixture, dict) or not isinstance(batch, dict):
        raise ValueError("expected a trace and an ordered factor fixture")
    strategy = batch.get("strategy")
    if strategy not in ("hub", "paired") or any(type(batch.get(k)) is not bool for k in ("plus", "inverse")):
        raise ValueError("factor replay requires hub or paired and Boolean flags")
    plus, inverse = batch["plus"], batch["inverse"]
    left, right = _factor(fixture, "source"), _factor(fixture, "target")
    pivots = pairs(batch.get("pairs"))
    if any(s not in left or t not in right for s, t in pivots):
        raise ValueError("pivot absent from factor")
    if len(set(pivots)) > 4096:
        raise LimitExceeded("distinct_pairs")
    trace = simulate(graph, pivots, plus, inverse, strategy, endpoints=left.keys() | right.keys())
    check_trace(trace, batch)
    count = _coverage(graph, left, right, trace)
    if "count" in fixture and (type(fixture["count"]) is not int or fixture["count"] != count):
        raise ValueError("factor count disagrees with trace certificates")
    opt = minimum_rectangle(graph, left, right, plus=plus, inverse=inverse, labels=strategy == "hub").cost
    work = len(trace["events"])
    if not opt <= work <= 2 * opt:
        raise ArithmeticError("factor cost bound violated")
    return dict(batch=index, strategy=strategy, plus=plus, inverse=inverse, sources=len(left), targets=len(right),
                rows=sum(left.values()) * sum(right.values()), demands=len(left) * len(right), pivots=len(pivots),
                matches=count, work=work, opt=opt, ratio=str(Fraction(work, opt)) if opt else None)
