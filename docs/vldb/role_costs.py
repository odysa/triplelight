"""Short certificates for exact retained-prefix prices and online controls."""

from collections import Counter, defaultdict


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _ranks(certs):
    return tuple(sorted({pair[i] for pair in certs}) for i in range(2))


def solve(certs):
    """Use one flow to produce both a prefix vector and an event packing."""
    from bench.vldb.crj.oracle.cut import PrefixCut

    xs, ys = defaultdict(set), defaultdict(set)
    clauses = []
    for (s, t), cert in sorted(certs.items()):
        for a, b in cert.clauses():
            xs[s].add(a)
            ys[t].add(b)
            clauses.append((s, t, a, b))

    cut = PrefixCut(xs, ys)
    for s, t, a, b in clauses:
        cut.imply(cut.forward[s][a], cut.reverse[t][b])
    allocation = cut.solve()
    packing = []
    # The reverse residual of a cross-edge is the flow sent through this clause.
    # Chain and source/sink arcs never cross from a forward to a reverse node.
    nodes = {(cut.forward[s][a], cut.reverse[t][b]): (s, t, a, b)
             for s, t, a, b in clauses}
    flow = cut.flow
    for u in sorted({u for u, _ in nodes}):
        for edge in flow.edges[u]:
            clause = nodes.get((u, flow.to[edge]))
            if clause and flow.capacity[edge ^ 1]:
                packing.append([*clause, flow.capacity[edge ^ 1]])
    rows, cols = _ranks(certs)
    return {"forward": [allocation.forward[s] for s in rows],
            "reverse": [allocation.reverse[t] for t in cols], "pack": sorted(packing)}


def _bounds(vector, keys):
    require(len(vector) == len(keys), "wrong number of prefix lengths")
    require(all(type(x) is int and x >= 0 for x in vector), "invalid prefix")
    return dict(zip(keys, vector))


def verify(certs, proof):
    """No flow code. Upper by the published vector, lower by disjoint event pairs."""
    rows, cols = _ranks(certs)
    x = _bounds(proof["forward"], rows)
    y = _bounds(proof["reverse"], cols)
    require(all(any(x[s] >= a and y[t] >= b for a, b in c.points)
                for (s, t), c in certs.items()), "infeasible prefixes")
    upper = sum(x.values()) + sum(y.values())
    deadlines = defaultdict(Counter)
    lower = 0
    clauses = {(s, t, a, b) for (s, t), c in certs.items()
               for (_, b), (a, _) in zip(c.points, c.points[1:])}
    for s, t, a, b, count in proof["pack"]:
        require(all(type(z) is int for z in (s, t, a, b, count)) and count > 0,
                "invalid pack")
        require((s, t, a, b) in clauses, "unknown deadline pair")
        deadlines[0, s][a] += count
        deadlines[1, t][b] += count
        lower += count
    for booked in deadlines.values():
        allocated = 0
        for end, amount in sorted(booked.items()):
            allocated += amount
            require(allocated <= end, "overlapping event charges")
    require(lower == upper, "price gap")
    return upper


def paired(certs, early=False):
    """First-occurrence class order. Jump across complete unresolved rounds."""
    x, y = Counter(), Counter()
    for (s, t), cert in sorted(certs.items()):
        step = min(max(0, a - x[s], b - y[t]) for a, b in cert.points)
        if step:
            x[s] += step
            y[t] += step
            require(not cert.decided(x[s] - 1, y[t] - 1), "jump passed an earlier proof")
            if early and cert.decided(x[s], y[t] - 1):
                y[t] -= 1
        require(cert.decided(x[s], y[t]), "unfinished pivot")
    return sum(x.values()) + sum(y.values())


def price(certs, proof):
    optimum = verify(certs, proof)
    work = paired(certs)
    require(optimum <= work <= 2 * optimum, "paired guarantee failed")
    early = paired(certs, early=True)
    require(optimum <= early, "early undercut optimum")
    x, y = Counter(), Counter()
    for (s, t), cert in certs.items():
        x[s] = max(x[s], cert.points[-1][0])
        y[t] = max(y[t], cert.points[0][1])
    return dict(optimum=optimum, paired=work, early=early, forward=sum(x.values()),
                reverse=sum(y.values()), packs=len(proof["pack"]))
