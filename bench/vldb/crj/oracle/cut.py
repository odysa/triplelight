"""Exact offline purchase of retained, deterministic traversal prefixes."""
from collections import deque
from dataclasses import dataclass
from itertools import product
from math import prod


@dataclass(frozen=True)
class Certificate:
    """Minimal true cells, ordered by increasing forward and decreasing reverse work."""

    points: tuple[tuple[int, int], ...]

    def __post_init__(self):
        if not self.points or self.points[0][0] != 0 or self.points[-1][1] != 0:
            raise ValueError("each axis must eventually certify the pair")
        previous = None
        for x, y in self.points:
            if type(x) is not int or type(y) is not int or min(x, y) < 0:
                raise ValueError("prefix lengths must be nonnegative integers")
            if previous and (previous[0] >= x or previous[1] <= y):
                raise ValueError("certificate points must form a strict staircase")
            previous = x, y

    @classmethod
    def witnesses(cls, forward, reverse, meetings=()):
        points = []
        for x, y in sorted([(forward, 0), (0, reverse), *meetings]):
            if not points or y < points[-1][1]:
                points.append((x, y))
        return cls(tuple(points))

    def decided(self, x, y):
        return any(x >= a and y >= b for a, b in self.points)

    def clauses(self):
        """Each maximal false cell (a-1,b-1) requires x >= a or y >= b."""
        for (_, b), (a, _) in zip(self.points, self.points[1:]):
            yield a, b


FREE = Certificate(((0, 0),))


@dataclass
class Allocation:
    forward: dict
    reverse: dict

    @property
    def cost(self):
        return sum(self.forward.values()) + sum(self.reverse.values())

    def check(self, demands):
        for (s, t), certificate in demands.items():
            if not certificate.decided(self.forward[s], self.reverse[t]):
                raise ArithmeticError("reconstructed lengths do not certify every demand")


def brute_force(demands, limit=1_000_000):
    """Enumerate integer vectors directly. Beyond the last useful point only cost can rise."""
    forward, reverse = {}, {}
    for (s, t), cert in demands.items():
        forward[s] = max(forward.get(s, 0), cert.points[-1][0])
        reverse[t] = max(reverse.get(t, 0), cert.points[0][1])
    sizes = [n + 1 for n in (*forward.values(), *reverse.values())]
    if prod(sizes) > limit:
        raise ValueError("brute-force vector limit exceeded")
    best = None
    for vector in product(*(range(n) for n in sizes)):
        if best is not None and sum(vector) >= best.cost:
            continue
        x = dict(zip(forward, vector))
        y = dict(zip(reverse, vector[len(forward):]))
        if all(cert.decided(x[s], y[t]) for (s, t), cert in demands.items()):
            best = Allocation(x, y)
    if best is None:
        raise ArithmeticError("no finite certificate allocation")
    return best


class _Flow:
    """Integral blocking flows with an explicit stack for long implication chains."""

    def __init__(self):
        self.edges = []
        self.to = []
        self.capacity = []

    def node(self):
        self.edges.append([])
        return len(self.edges) - 1

    def arc(self, u, v, capacity):
        i = len(self.to)
        self.edges[u].append(i)
        self.edges[v].append(i + 1)
        self.to.extend((v, u))
        self.capacity.extend((capacity, 0))

    def cut(self, source, sink):
        total = 0
        while True:
            depth = [-1] * len(self.edges)
            depth[source] = 0
            queue = deque([source])
            while queue:
                u = queue.popleft()
                for edge in self.edges[u]:
                    v = self.to[edge]
                    if self.capacity[edge] and depth[v] < 0:
                        depth[v] = depth[u] + 1
                        queue.append(v)
            if depth[sink] < 0:
                return total, [d >= 0 for d in depth]

            cursor = [0] * len(self.edges)
            path = []
            u = source
            while True:
                if u == sink:
                    amount = min(self.capacity[e] for e in path)
                    for edge in path:
                        self.capacity[edge] -= amount
                        self.capacity[edge ^ 1] += amount
                    total += amount
                    path.clear()
                    u = source
                for i in range(cursor[u], len(self.edges[u])):
                    edge = self.edges[u][i]
                    v = self.to[edge]
                    if self.capacity[edge] and depth[v] == depth[u] + 1:
                        cursor[u] = i
                        path.append(edge)
                        u = v
                        break
                else:
                    cursor[u] = len(self.edges[u])
                    if not path:
                        break
                    u = self.to[path.pop() ^ 1]
                    cursor[u] += 1


def _network(nodes, arcs):
    if type(nodes) is not int or nodes < 2:
        raise ValueError("missing source or sink")
    flow = _Flow()
    for _ in range(nodes):
        flow.node()
    for u, v, capacity in arcs:
        if (type(u) is not int or type(v) is not int or type(capacity) is not int
                or not 0 <= u < nodes or not 0 <= v < nodes or capacity < 0):
            raise ValueError("invalid cut arc")
        if u != v and capacity:
            flow.arc(u, v, capacity)
    return flow


def minimum_cut(nodes, arcs):
    """Return the integral 0-to-1 cut cost and source-side vertex set for a finite directed graph."""
    price, side = _network(nodes, arcs).cut(0, 1)
    return price, frozenset(i for i, active in enumerate(side) if active)


def residual_cut(nodes, arcs):
    """Return the price and positive residual adjacency describing every minimum 0-to-1 cut.

    A source side attains the minimum exactly when it contains 0, excludes 1
    and is closed under all the returned implications.
    """
    flow = _network(nodes, arcs)
    price, _ = flow.cut(0, 1)
    adjacency = tuple(tuple(sorted({flow.to[e] for e in edges if flow.capacity[e]}))
                      for edges in flow.edges)
    return price, adjacency


class PrefixCut:
    """Keep only lengths appearing in clauses, charging each gap in full."""

    def __init__(self, forward, reverse):
        self.flow = _Flow()
        self.source, self.sink = self.flow.node(), self.flow.node()
        finite = sum(max(marks, default=0) for marks in (*forward.values(), *reverse.values()))
        # Python integers do not wrap. Reject a capacity outside the portable u64 domain.
        self.infinity = finite + 1
        if self.infinity >= 1 << 64:
            raise OverflowError("total prefix capacity leaves no u64 implication cost")
        self.forward = self._chains(forward, False)
        self.reverse = self._chains(reverse, True)

    def node(self):
        return self.flow.node()

    def imply(self, u, v):
        self.flow.arc(u, v, self.infinity)

    def _chains(self, lengths, reverse):
        chains = {}
        for root, marks in lengths.items():
            chain = {}
            previous = 0
            for k in sorted(marks):
                if type(k) is not int or k <= previous:
                    raise ValueError("purchased prefix lengths must strictly increase")
                vertex = self.node()
                if reverse:
                    self.flow.arc(vertex, self.sink, k - previous)
                    if previous:
                        self.imply(vertex, chain[previous])
                else:
                    self.flow.arc(self.source, vertex, k - previous)
                    if previous:
                        self.imply(chain[previous], vertex)
                chain[k] = vertex
                previous = k
            chains[root] = chain
        return chains

    def solve(self, *, solver=None):
        if solver is None:
            value, source_side = self.flow.cut(self.source, self.sink)
        else:
            value, source_side = solver(self.flow, self.source, self.sink)

        def decode(chains, purchased_side):
            answer = {}
            for root, chain in chains.items():
                length = 0
                stopped = False
                for k, v in chain.items():
                    if source_side[v] == purchased_side:
                        if stopped:
                            raise ArithmeticError("non-prefix cut")
                        length = k
                    else:
                        stopped = True
                answer[root] = length
            return answer

        result = Allocation(decode(self.forward, False), decode(self.reverse, True))
        if result.cost != value or value >= self.infinity:
            raise ArithmeticError("flow and prefix cost disagree")
        return result


def minimum(demands, *, solver=None):
    forward, reverse = {}, {}
    for (s, t), cert in demands.items():
        xs, ys = forward.setdefault(s, set()), reverse.setdefault(t, set())
        for x, y in cert.clauses():
            xs.add(x)
            ys.add(y)
    cut = PrefixCut(forward, reverse)
    for (s, t), cert in demands.items():
        for x, y in cert.clauses():
            cut.imply(cut.forward[s][x], cut.reverse[t][y])
    result = cut.solve(solver=solver)
    result.check(demands)
    return result
