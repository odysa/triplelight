"""Derive truth and work predictions from the serialized bytes."""

from bisect import bisect_left
from io import BytesIO
from suite import require


def components(raw):
    lines = BytesIO(raw)
    last = next(lines)
    require(last == b"<urn:a:a> <urn:a:b> <urn:a:c> .\n", "guard triple")
    prefix = None
    arcs, labels = {}, {}
    for line in lines:
        require(line > last, "unsorted or duplicate RDF row")
        last = line
        x, p, y, end = line.split(b" ")
        if x[:-5] != prefix:
            if prefix is not None:
                yield prefix.decode(), arcs
            prefix = x[:-5]
            arcs = {}
            labels = {prefix + b"p>": 0, prefix + b"q>": 1}
        require(y[:-5] == prefix and p in labels and end == b".\n", "component")
        require(
            x.endswith(b">") and y.endswith(b">") and x[-5:-1].isdigit() and y[-5:-1].isdigit(),
            "vertices",
        )
        arcs.setdefault((int(x[-5:-1]), labels[p]), []).append(int(y[-5:-1]))
    yield prefix.decode(), arcs


def positives(ids, adj):
    """Warshall over positive walks only. No identity bits are seeded."""
    rank = {v: i for i, v in enumerate(ids)}
    rows = []
    for group in adj:
        bits = 0
        for y in group:
            if y in rank:
                bits |= 1 << rank[y]
        rows.append(bits)
    for y, targets in enumerate(rows):
        bit = 1 << y
        for i, row in enumerate(rows):
            if row & bit:
                rows[i] = row | targets
    return [v for i, v in enumerate(ids) if rows[i] & (1 << i)]


def endpoint_cost(arcs, ids, answer, swapped):
    subjects = [sorted(x for x, p in arcs if p == arm) for arm in (0, 1)]
    objects = [sorted({y for (x, p), ys in arcs.items() if p == arm for y in ys}) for arm in (0, 1)]
    terms = sorted(set(subjects[0] + subjects[1] + objects[0] + objects[1]))
    label = {v: i + 2 for i, v in enumerate(terms)}
    streams = [[list(map(label.__getitem__, col)) for col in axis] for axis in (subjects, objects)]
    held = [[0, 0], [0, 0]]
    fill = 0
    end = len(terms) + 2

    def lower(axis, bound):
        nonlocal fill
        for p in (swapped, 1 - swapped):
            col = streams[axis][p]
            if held[axis][p] < bound:
                fill += 1
                j = bisect_left(col, bound)
                held[axis][p] = col[j] if j < len(col) else end
            if held[axis][p] == bound:
                return bound
        return min(held[axis])

    result = []
    bound = 1
    while True:
        x = lower(0, bound)
        if x == end:
            break
        y = lower(1, x)
        if y == end:
            break
        if y == x:
            result.append(terms[y - 2])
        bound = y + int(x == y)
    require(result == ids, "candidate enumeration")
    cursor = -1
    order = 0
    col = subjects[swapped]
    for x in answer:
        if cursor < x:
            order += 1
            j = bisect_left(col, x)
            cursor = col[j] if j < len(col) else 10000
    return dict(fill_seeks=fill, order_seeks=order)


def walk(ids, adj, arcs, mode):
    """Use explicit slot lists to model the three successor rules, with no compressed state."""
    n = len(ids)
    unseen = set(range(n))
    negatives = set()
    positions = {}
    active = []
    path = []
    roots = []
    loops = set()
    active_peak = depth_peak = logical = co_seeks = 0
    early = [0, 0]

    def open_rank(i):
        nonlocal active_peak, depth_peak
        positions[i] = len(active)
        roots.append(len(active))
        path.append(i)
        active.append(i)
        unseen.remove(i)
        active_peak = max(active_peak, len(active))
        depth_peak = max(depth_peak, len(path))

    while unseen:
        root = min(unseen)
        open_rank(root)
        bound = root
        while path:
            x = path[-1]
            entry = positions[x]
            c = roots[-1]
            while True:
                if mode == "G":
                    if not c and bound > root:
                        while bound < n and bound not in unseen:
                            bound += 1
                elif mode == "H" and c > 8:
                    while bound in negatives:
                        bound += 1
                else:
                    protect = entry == c == len(active) - 1 and (mode == "H" or x not in loops)
                    while (
                        bound < n
                        and bound not in unseen
                        and positions.get(bound, n) >= c
                        and not (protect and x == bound)
                    ):
                        bound += 1
                if bound >= n:
                    y = n
                    break
                start = ids[bound]
                logical += 1
                neighbors = adj[x]
                j = bisect_left(neighbors, start)
                if j == len(neighbors):
                    y = n
                    break
                u = neighbors[j]
                if u == start:
                    for label in (0, 1):
                        values = arcs.get((ids[x], label), ())
                        k = bisect_left(values, u)
                        early[label] += int(k < len(values) and values[k] == u)
                y = bisect_left(ids, u, bound)
                if y < n and ids[y] == u:
                    break
                co_seeks += 1
                bound = y
            if y < n:
                bound = y + 1
                if y in unseen:
                    open_rank(y)
                    bound = root
                elif x == y:
                    loops.add(x)
                elif y in positions:
                    while roots[-1] > positions[y]:
                        roots.pop()
            else:
                path.pop()
                bound = x + 1
                if c == entry:
                    if entry == len(active) - 1 and x not in loops:
                        negatives.add(x)
                    for v in active[entry:]:
                        del positions[v]
                    del active[entry:]
                    roots.pop()
    require(not (active or roots or positions), "unclosed traversal")
    survivors = [v for i, v in enumerate(ids) if i not in negatives]
    return (
        survivors,
        dict(active_peak=active_peak, depth_peak=depth_peak, logical=logical, outsiders=co_seeks),
        early,
    )


def derive(data, cases):
    index = {item["query"]: name for name, item in cases.items()}
    records = {}
    for prefix, arcs in components(data):
        ids = sorted({x for x, p in arcs} & {v for values in arcs.values() for v in values})
        adj = [sorted(set(arcs.get((x, 0), []) + arcs.get((x, 1), []))) for x in ids]
        answers = positives(ids, adj)
        outcomes = {}
        for arm in "GHE":
            result, counters, early = walk(ids, adj, arcs, arm)
            require(result == answers, "traversal disagrees with positive walks")
            outcomes[arm] = counters, early
        for swapped, pair in enumerate(("pq", "qp")):
            path = "|".join(prefix + label + ">" for label in pair)
            q = "SELECT ?x WHERE { ?x (" + path + ")+ ?x . } ORDER BY ?x"
            name = index.get(q)
            require(name and name not in records, "paired query identity")
            case = cases[name]
            require(
                case["expected"] == [prefix + f"{i:04d}>" for i in answers] and case["order"],
                "answer order",
            )
            require(
                case["stats"] == dict(arms=2, candidates=len(ids), rows=len(answers)), "truth census"
            )
            shared = endpoint_cost(arcs, ids, answers, swapped)
            records[name] = {}
            for arm, (counters, early) in outcomes.items():
                hits = early[swapped]
                physical = 2 * counters["logical"] - hits
                records[name][arm] = dict(**shared, **counters, early=hits, edge_seeks=physical)
    require(records.keys() == cases.keys(), "query coverage")
    return records
