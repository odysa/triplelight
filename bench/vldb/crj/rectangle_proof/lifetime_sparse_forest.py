"""Static centroid order for arbitrary sparse forests, with no size prediction."""
from collections import Counter


def _adjacency(edges):
    # Source-major distinct cells already put both neighborhoods in partner order.
    graph = {}
    for i, j in edges:
        graph.setdefault(i, []).append(~j)
        graph.setdefault(~j, []).append(i)
    return graph


def _parts(edges):
    """Partition an entire forest, rejecting a component containing a cycle."""
    graph = _adjacency(edges)
    root = {}
    groups = {}
    for u in graph:
        if u in root:
            continue
        todo = [u]
        root[u] = u
        degree = 0
        for v in todo:
            degree += len(graph[v])
            for w in graph[v]:
                if w not in root:
                    root[w] = u
                    todo.append(w)
        if degree != 2*(len(todo)-1):
            raise ValueError("cyclic support")
        groups[u] = []
    for p in edges:
        groups[root[p[0]]].append(p)
    return groups.values()


def _centroid(graph):
    start = next(iter(graph))
    parent = {start: None}
    order = [start]
    for v in order:
        for w in graph[v]:
            if w != parent[v]:
                parent[w] = v
                order.append(w)
    weight = Counter()
    for v in reversed(order):
        weight[v] += 1
        if 2*weight[v] > len(graph):
            return v
        weight[parent[v]] += weight[v]
    raise ArithmeticError("missing centroid")


def _split(edges):
    graph = _adjacency(edges)
    center = _centroid(graph)
    branch = {v: [] for v in graph[center]}
    label = {center: center}
    for v in branch:
        label[v] = v
        todo = [v]
        for x in todo:
            for y in graph[x]:
                if y not in label:
                    label[y] = v
                    todo.append(y)
    for i, j in edges:
        branch[label[~j if i == center else i]].append((i, j))
    if any(not 1 <= len(blob) <= (len(edges)+1)//2 for blob in branch.values()):
        raise ArithmeticError("unbalanced branch")
    return branch.values()


class Plan:
    def __init__(self, support):
        stats = self.stats = Counter()
        self.cells = []

        def visit(edges, depth):
            stats["subproblem_edges"] += len(edges)
            if len(edges) == 1:
                stats["levels"] = max(depth, stats["levels"])
                self.cells.append(edges[0])
                return
            stats["centers"] += 1
            for group in _split(edges):
                visit(group, depth+1)

        for edges in _parts(list(support.positions())):
            stats["components"] += 1
            visit(edges, 0)
        if stats["levels"] > (len(self.cells)-1).bit_length():
            raise ArithmeticError("too many centroid levels")

    def price(self, profile):
        """Check ordered partner traces and compare against pair and final floors."""
        d = profile.support
        paid = peak = pre = 0
        pointers = ([0]*len(d.rows), [0]*len(d.cols))
        charged = ([0]*len(d.rows), [0]*len(d.cols))
        for i, j in self.cells:
            for k, (x, y, line) in enumerate(((i, j, d.rows[i]), (j, i, d.cols[j]))):
                if line[pointers[k][x]] != y:
                    raise ArithmeticError("out-of-order centroid branch")
                pointers[k][x] += 1
                delta = profile.steps[i, j][k]
                charged[k][x] += delta
                paid += delta
            peak = max(peak, paid)
            pre = max(pre, charged[0][i]+charged[1][j])
            paid -= profile.ends[i, j]
        retention = sum(map(sum, profile.rest))
        single = max(map(max, profile.fees))
        limit = pre+max(0, self.stats["levels"]-1)*single+retention
        if peak > limit or paid != retention or len(set(self.cells)) != len(profile.steps):
            raise ArithmeticError("centroid bound")
        return dict(peak=peak, local=pre, single=single, retention=retention, bound=limit)
