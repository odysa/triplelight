"""Translate 3-CNF into a bipartite product catalog with a matching of known answers."""
from itertools import product

from .factor_span import require


class Construction:
    def __init__(self):
        self.color = []
        self.rows = {}
        self.prior = {}
        self.gadgets = []

    def vertex(self, side):
        self.color.append(side)
        return len(self.color) - 1

    def edge(self, u, v, value=None):
        require(self.color[u] != self.color[v], "non-bipartite gadget")
        key = len(self.rows)
        self.rows[key] = tuple(sorted((u, v)))
        if value is not None:
            self.prior[key] = value
        return key

    def stage(self, start, branches):
        end = self.vertex(0)
        for branch in branches:
            path = [start, *branch, end]
            for u, v in zip(path, path[1:]):
                self.edge(u, v)
        self.gadgets.append((start, end, branches))
        return end


def construct(clauses):
    require(clauses and all(len(c) == 3 and all(type(x) is int and x for x in c) for c in clauses), "3-CNF only")
    graph = Construction()
    s = last = graph.vertex(0)
    positions = [(i, j, literal) for i, c in enumerate(clauses) for j, literal in enumerate(c)]
    blockers = {}
    for variable in sorted({abs(literal) for _, _, literal in positions}):
        paths = []
        for value in (False, True):
            path = [graph.vertex(1)]
            for i, j, literal in positions:
                if abs(literal) == variable and (literal > 0) != value:
                    blockers[i, j] = graph.vertex(0)
                    path.extend([blockers[i, j], graph.vertex(1)])
            paths.append(path)
        last = graph.stage(last, paths)
    for i in range(len(clauses)):
        paths = []
        for j in range(3):
            x = graph.vertex(1)
            graph.edge(blockers[i, j], x, 0)
            paths.append([x])
        last = graph.stage(last, paths)
    t = graph.vertex(1)
    graph.edge(last, t)
    graph.edge(s, graph.vertex(1), 4)
    graph.edge(t, graph.vertex(0), 4)
    key = graph.edge(s, t)
    matching = [x for label in graph.prior for x in graph.rows[label]]
    require(len(matching) == len(set(matching)) and len(set(graph.rows.values())) == len(graph.rows),
            "repeated support or prior endpoint")
    return graph, key


def satisfy(clauses):
    variables = sorted({abs(x) for c in clauses for x in c})
    for values in product((False, True), repeat=len(variables)):
        solution = dict(zip(variables, values, strict=True))
        choices = []
        for clause in clauses:
            index = next((j for j, x in enumerate(clause) if solution[abs(x)] == (x > 0)), None)
            if index is None:
                break
            choices.append(index)
        else:
            return list(map(int, values)) + choices
    return None


def assignment(graph, route):
    active = {x for k, v in graph.prior.items() if v for x in graph.rows[k]}
    if route is not None:
        for (start, end, paths), i in zip(graph.gadgets, route, strict=True):
            active.update((start, end, *paths[i]))
    return [2 if i in active else 0 for i in range(len(graph.color))]
