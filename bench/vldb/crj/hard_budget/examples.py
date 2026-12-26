"""Small realizable instances, built from a simple undirected graph."""
from itertools import combinations

from ..oracle.graph import Cursor, Graph, offline


def incidence(n, links, degree, excess):
    """Issue n disjoint negative demands. Every shared sink has indegree two."""
    if excess % 2 or not 0 <= excess <= 2 * degree:
        raise ValueError("expected an even private cost difference")
    demands = [(2 * i + 1, 2 * i + 2) for i in range(n)]
    arcs = []
    fresh = 2 * n
    padding = [degree] * n
    seen = set()
    for i, j in links:
        if not 0 <= i < j < n or (i, j) in seen:
            raise ValueError("expected distinct edges of a simple graph")
        seen.add((i, j))
        fresh += 1
        for v in (i, j):
            arcs.append((demands[v][0], fresh))
            padding[v] -= 1
    for (s, t), pad in zip(demands, padding, strict=True):
        if pad < 0:
            raise ValueError("requested degree is too small")
        for _ in range(pad):
            fresh += 1
            arcs.append((s, fresh))
        for _ in range(degree - excess // 2):
            fresh += 1
            arcs.append((fresh, t))
    return Graph(range(1, fresh + 1), arcs), demands


def profiles(graph, demands, *, plus=True, inverse=False):
    """One ordered BFS per role-root, including actual empty-list events."""
    tapes = {}
    if not demands:
        return tapes, offline(graph, demands, plus, inverse)
    for role, roots, adj in zip("fr", zip(*demands), graph.orient(inverse), strict=True):
        for root in dict.fromkeys(roots):
            cursor, previous = Cursor(root, adj), None
            tape = tapes[role, root] = []
            while not cursor.done:
                tape.append((role, cursor.pending[0], previous))
                previous = cursor.step()
    return tapes, offline(graph, demands, plus, inverse)


def linked(groups):
    """A chain of eight-vertex cliques. Each extra demand imposes precedence."""
    arcs = [edge for i in range(groups) for edge in combinations(range(8 * i, 8 * i + 8), 2)]
    graph, rows = incidence(8 * groups, arcs, 7, 2)
    for j in range(8, 8 * groups, 8):
        rows.append((rows[j - 1][0], rows[j][1]))
    return profiles(graph, rows)


def cycle():
    """All four forward roots consume identical cells in different orders."""
    edges = [(1, 2), (2, 3), (3, 4), (4, 1), (9, 5), (10, 6),
             (11, 7), (12, 7), (13, 8), (14, 8)]
    rows = [(s, t) for s in range(1, 5) for t in range(5, 9)]
    return profiles(Graph(range(1, 15), edges), rows)
