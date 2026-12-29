"""Device-free small graph check of projection, SCC certification and positive reachability."""

from itertools import product

from answers import need


def walk(edges, start):
    # A zero-length path must never answer a positive closure.
    reached = {target for source, target in edges if source == start}
    todo = list(reached)
    while todo:
        pivot = todo.pop()
        for source, target in edges:
            if source == pivot and target not in reached:
                reached.add(target)
                todo.append(target)
    return reached


def certificate(nodes, edges, partition):
    need(set(partition) == nodes and all(partition[u] <= partition[v] for u, v in edges), "block order")
    hits = set()
    for tag in set(partition.values()):
        block = {v for v in nodes if partition[v] == tag}
        root = min(block)
        arcs = {(u, v) for u, v in edges if u in block and v in block}
        for orientation in (arcs, {(v, u) for u, v in arcs}):
            need(walk(orientation, root) | {root} == block, "disconnected block")
        hits.update(u for u, _ in arcs)
    return hits


def project(domain, edges):
    # Independent three-node model. Peel source components using mutual reachability.
    graph = {(u, v) for u, v in edges if u in domain and v in domain}
    reach = {v: walk(graph, v) | {v} for v in domain}
    left, labels = set(domain), {}
    while left:
        candidate = next(u for u in sorted(left) if all(v in reach[u] or u not in reach[v] for v in left))
        group = {v for v in reach[candidate] & left if candidate in reach[v]}
        label = len(labels)
        labels.update(dict.fromkeys(group, label))
        left -= group
    result = certificate(domain, graph, labels)
    return sum(1 << i for i in result)


def direct(edges):
    # Positive Boolean transitive closure, with no diagonal initialization.
    reach = set(edges)
    for pivot in range(3):
        reach |= {(u, v) for u, mid in reach for node, v in reach if mid == node == pivot}
    return sum(1 << i for i in range(3) if (i, i) in reach)


def exhaustive():
    universe = list(product(range(3), repeat=2))
    graphs = [{edge for bit, edge in enumerate(universe) if code >> bit & 1} for code in range(512)]
    truth = [direct(edges) for edges in graphs]
    domains = [{i for i in range(3) if mask >> i & 1} for mask in range(8)]
    candidates = [sum(1 << v for v in {v for _, v in edges}) for edges in graphs]
    answers = [[project(nodes, edges) for edges in graphs] for nodes in domains]
    missed = 0
    for red, blue in product(range(512), repeat=2):
        both = red | blue
        # Either color can contribute vertices to the common projected domain.
        projected = answers[candidates[both]]
        need(projected[red] == truth[red] and projected[blue] == truth[blue] and
             projected[both] == truth[both], "projection disagreement")
        missed += (truth[red] | truth[blue]) != truth[both]
    return missed
