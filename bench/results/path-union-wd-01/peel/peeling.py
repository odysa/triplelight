"""Finite directed graphs with labeled arcs. All graph arguments use sets of triples."""

from collections import deque


def require(condition, message):
    if not condition:
        raise ValueError(message)


def incidence(vertices, triples):
    outgoing = {v: [] for v in vertices}
    incoming = {v: [] for v in vertices}
    for u, _, v in triples:
        require(u in vertices and v in vertices, "unknown endpoint")
        outgoing[u].append(v)
        incoming[v].append(u)
    return outgoing, incoming


def trim(vertices, triples):
    """Leave all labels intact. Return deletion order and every induced triple."""
    outgoing, incoming = incidence(vertices, triples)
    live = set(vertices)
    degrees = {v: [len(outgoing[v]), len(incoming[v])] for v in vertices}
    todo = deque(v for v in vertices if 0 in degrees[v])
    removed = []
    while todo:
        node = todo.popleft()
        if node not in live:
            continue
        require(0 in degrees[node], "invalid deletion")
        removed.append(node)
        live.remove(node)
        for slot, adjacent in enumerate((incoming[node], outgoing[node])):
            for neighbor in adjacent:
                if neighbor in live:
                    degrees[neighbor][slot] -= 1
                    if degrees[neighbor][slot] == 0:
                        todo.append(neighbor)
    return removed, {(s, p, o) for s, p, o in triples if s in live and o in live}


def certify(vertices, triples, order, residual):
    """Check a proposed deletion history from incidence inequalities, independently of any queue."""
    rank = {v: i for i, v in enumerate(order)}
    require(len(rank) == len(order) and rank.keys() <= vertices, "deletion order")
    keep = vertices - rank.keys()
    rank.update(dict.fromkeys(keep, len(order)))
    has_in, has_out, remaining = set(), set(), set()
    for u, label, v in triples:
        require(u in rank and v in rank, "unknown endpoint")
        if rank[u] <= rank[v]:
            has_out.add(u)
        if rank[v] <= rank[u]:
            has_in.add(v)
        if u in keep and v in keep:
            remaining.add((u, label, v))
    require(has_in & has_out == keep, "unsupported deletion or unpeeled vertex")
    require(remaining == residual, "induced edges")
    return dict(source=len(has_out - has_in), sink=len(has_in - has_out),
                isolated=len(vertices - has_in - has_out), retained=len(keep))


def closed_walks(vertices, triples):
    """Iterative Tarjan search. A singleton contributes exactly when it has a loop."""
    edges = {v: [] for v in vertices}
    answer = set()
    for u, _, v in triples:
        require(u in vertices and v in vertices, "unknown endpoint")
        edges[u].append(v)
        if u == v:
            answer.add(u)
    order, low, stack, pending = {}, {}, [], set()
    for root in vertices:
        if root in order:
            continue
        frames = [(root, 0)]
        while frames:
            v, index = frames[-1]
            if not index:
                order[v] = low[v] = len(order)
                stack.append(v)
                pending.add(v)
            if index < len(edges[v]):
                w = edges[v][index]
                frames[-1] = v, index + 1
                if w not in order:
                    frames.append((w, 0))
                elif w in pending:
                    low[v] = min(low[v], order[w])
                continue
            frames.pop()
            if frames:
                parent = frames[-1][0]
                low[parent] = min(low[parent], low[v])
            if low[v] == order[v]:
                group = []
                while True:
                    w = stack.pop()
                    pending.remove(w)
                    group.append(w)
                    if w == v:
                        break
                if len(group) > 1:
                    answer.update(group)
    return answer
