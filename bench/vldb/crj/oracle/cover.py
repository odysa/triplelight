"""An exact minimum-root baseline on the observed bipartite demand graph.

This is a Boolean, early-stopping adaptation of the vertex-cover strategy
in Dong et al. (SPAA 2025). It is independent of oracle traversal lengths.
"""
from fractions import Fraction

from .cut import Certificate, minimum
from .graph import Cursor, Graph, LimitExceeded, offline, pairs


def root_cover(demands, transpose):
    unit = Certificate.witnesses(1, 1)
    edges = {(t, s) if transpose else (s, t): unit for s, t in demands}
    solution = minimum(edges)
    f, r = solution.forward, solution.reverse
    return (r, f) if transpose else (f, r)


def run(graph: Graph, rows, plus, inverse, prefer_reverse=False, limit=500_000):
    # Only free identities and predicate absence can be removed before
    # choosing the cover. The graph's adjacency and degrees are still hidden.
    decisions = {(s, t): graph.free(s, t, plus) for s, t in rows}
    demand = [p for p in decisions if decisions[p] is None]
    selected = root_cover(demand, prefer_reverse)
    oriented = graph.orient(inverse)
    cursors = {}
    work = 0
    for s, t in demand:
        f, r = selected[0][s], selected[1][t]
        reverse = not f or (r and prefer_reverse)
        origin, destination = (t, s) if reverse else (s, t)
        key = bool(reverse), origin
        if key not in cursors:
            cursors[key] = Cursor(origin, oriented[reverse])
        search = cursors[key]
        while destination not in search.arrived and not search.done:
            if work >= limit:
                raise LimitExceeded("cover_events")
            search.step()
            work += 1
        decisions[s, t] = destination in search.arrived
    if len(cursors) != sum(sum(d.values()) for d in selected):
        raise ArithmeticError("cover contains a redundant root")
    return decisions, len(cursors), work


def evaluate(graph, batch, index):
    if any(type(batch.get(k)) is not bool for k in ("plus", "inverse")):
        raise ValueError("invalid batch flags")
    rows = pairs(batch["pairs"])
    plus, inverse = batch["plus"], batch["inverse"]
    if len(set(rows)) > 4096:
        raise LimitExceeded("distinct_pairs")
    results = []
    measurements = [run(graph, rows, plus, inverse, preference) for preference in (False, True)]
    reference = offline(graph, rows, plus, inverse)
    optimum = minimum(reference.one_sided).cost
    for arm, (answers, roots, work) in zip(("cover_forward", "cover_reverse"), measurements):
        if answers != reference.decisions or work < optimum or (not optimum and work):
            raise ArithmeticError("cover and exact certificate model disagree")
        results.append(dict(batch=index, strategy=arm, demands=len(answers), roots=roots,
                            work=work, opt=optimum, ratio=str(Fraction(work, optimum)) if optimum else None))
    return results
