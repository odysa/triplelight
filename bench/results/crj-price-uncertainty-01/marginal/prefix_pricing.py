"""Exact prices on finite directed cursor traces. Python 3.10+, standard library."""
from collections import defaultdict, deque
from fractions import Fraction as Q
from itertools import product


class Instance:
    """Each trace is an ordered list of cell labels, unique within a cursor.
    Clauses (a,i,b,j) use zero-based forward/reverse cursor and event indices.
    The orientation is part of the cell identity.
    """

    def __init__(self, forward, reverse, clauses):
        self.cells = defaultdict(list)
        self.cursors = []
        self.forward = []
        self.reverse = []
        self.n = 0
        for role, traces, target in (("F", forward, self.forward), ("R", reverse, self.reverse)):
            for trace in traces:
                if not trace or len(set(trace)) != len(trace):
                    raise ValueError("expected a nonempty trace with no repeated cell")
                ids = tuple(range(self.n, self.n + len(trace)))
                self.n += len(trace)
                for event, label in zip(ids, trace):
                    self.cells[role, label].append(event)
                target.append(ids)
                self.cursors.append(ids)
        self.split = sum(map(len, self.forward))
        self.r = max(len(self.forward), len(self.reverse))
        if not self.r:
            raise ValueError("supply at least one trace")
        self.clauses = []
        for a, i, b, j in clauses:
            if min(a, i, b, j) < 0:
                raise ValueError("negative index")
            self.clauses.append((self.forward[a][i], self.reverse[b][j]))

    def plans(self):
        """Independent reference over prefix lengths, for small games only."""
        for lengths in product(*(range(len(ids) + 1) for ids in self.cursors)):
            chosen = frozenset(i for ids, length in zip(self.cursors, lengths) for i in ids[:length])
            if all(f in chosen or b in chosen for f, b in self.clauses):
                yield chosen

    def feasible(self, chosen):
        if any(i < 0 or i >= self.n for i in chosen):
            return False
        for ids in self.cursors:
            if any(j in chosen and i not in chosen for i, j in zip(ids, ids[1:])):
                return False
        return all(f in chosen or b in chosen for f, b in self.clauses)

    def feasible_x(self, x):
        return (len(x) == self.n and all(0 <= q <= 1 for q in x)
                and all(x[i] >= x[j] for ids in self.cursors for i, j in zip(ids, ids[1:]))
                and all(x[f] + x[b] >= 1 for f, b in self.clauses))

    def costs(self, chosen):
        loads = [sum(i in chosen for i in ids) for ids in self.cells.values()]
        return tuple(sum(min(k, m) for m in loads) for k in range(1, self.r + 1))

    def top(self, x):
        columns = [sorted((x[i] for i in ids), reverse=True) for ids in self.cells.values()]
        return tuple(sum(sum(col[:k]) for col in columns) for k in range(1, self.r + 1))

    def draw(self, x, t):
        if not 0 <= t < 1:
            raise ValueError("threshold must be in [0,1)")
        return frozenset(i for i, q in enumerate(x)
                         if (t < q if i < self.split else t >= 1 - q))

    def lottery(self, x):
        """The left endpoint of each positive interval includes all threshold ties."""
        x = tuple(Q(q) for q in x)
        if not self.feasible_x(x):
            raise ValueError("infeasible marginals")
        cuts = {Q(0), Q(1)}
        cuts.update(q if i < self.split else 1 - q for i, q in enumerate(x))
        boundaries = sorted(cuts)
        return tuple((b - a, self.draw(x, a)) for a, b in zip(boundaries, boundaries[1:]))


def marginals(n, lottery):
    return tuple(sum(q for q, chosen in lottery if i in chosen) for i in range(n))


def expected(game, lottery):
    return tuple(sum(p * game.costs(chosen)[k] for p, chosen in lottery)
                 for k in range(game.r))


def network(game, weights):
    """Nonnegative integer weights multiply the independent cap gadgets.
    For cap k alone set weights[k-1] = 1 and all other entries zero.
    Arc tags are for the independent mutation checks.
    """
    if len(weights) != game.r or any(type(w) is not int or w < 0 for w in weights):
        raise ValueError("one nonnegative integer coefficient per cap")
    source, sink, aux = game.n, game.n + 1, game.n + 2
    hard = 1 + game.n * sum(weights)
    arcs = []
    for ids in game.forward:
        for i, j in zip(ids, ids[1:]):
            arcs.append((i, j, hard, "prefix-F"))
    for ids in game.reverse:
        for i, j in zip(ids, ids[1:]):
            arcs.append((j, i, hard, "prefix-R"))
    for i, j in game.clauses:
        arcs.append((i, j, hard, "clause"))
    for k, w in enumerate(weights, start=1):
        if not w:
            continue
        for (role, _), ids in game.cells.items():
            if role == "F":
                arcs.append((source, aux, k*w, "cap-F"))
                arcs.extend((aux, i, w, "use-F") for i in ids)
            else:
                arcs.append((aux, sink, k*w, "cap-R"))
                arcs.extend((i, aux, w, "use-R") for i in ids)
            aux += 1
    return source, sink, arcs


def mincut(source, sink, arcs):
    """Edmonds-Karp, with max-flow/min-cut equality checked before returning."""
    residual = defaultdict(dict)
    for u, v, cap, _ in arcs:
        residual[u][v] = residual[u].get(v, 0) + cap
        residual[v].setdefault(u, 0)
    flow = 0
    while True:
        parent = {source: None}
        queue = deque([source])
        while queue and sink not in parent:
            u = queue.popleft()
            for v, room in residual[u].items():
                if room > 0 and v not in parent:
                    parent[v] = u
                    queue.append(v)
        if sink not in parent:
            value = sum(cap for u, v, cap, _ in arcs if u in parent and v not in parent)
            if flow != value:
                raise ArithmeticError("flow and cut disagree")
            return flow, frozenset(parent)
        path = []
        v = sink
        while v != source:
            u = parent[v]
            path.append((u, v))
            v = u
        added = min(residual[u][v] for u, v in path)
        for u, v in path:
            residual[u][v] -= added
            residual[v][u] += added
        flow += added


def optimum(game, weights):
    value, source_side = mincut(*network(game, weights))
    chosen = frozenset(i for i in range(game.n) if (i in source_side) == (i >= game.split))
    if not game.feasible(chosen) or sum(w*c for w,c in zip(weights,game.costs(chosen))) != value:
        raise ArithmeticError("cut does not decode to an equal-price feasible plan")
    return value, chosen


def optima(game):
    return tuple(optimum(game, tuple(int(i == k) for i in range(game.r)))[0]
                 for k in range(game.r))
