"""Two terminal chains of maximum combined cardinality in a precedence DAG."""
from heapq import heappop, heappush


class _Paths:
    """Acyclic network, then one shortest residual augmentation."""
    def __init__(self, vertices):
        self._links = [[] for _ in range(vertices)]
        self._to, self._fee, self._left = [], [], []

    def add(self, u, v, reward=False):
        k = len(self._to)
        self._to.extend((v, u))
        self._fee.extend((-int(reward), int(reward)))
        self._left.extend((1 if reward else 2, 0))
        self._links[u].append(k)
        self._links[v].append(k+1)

    def _push(self, path):
        u = len(self._links)-1
        while u:
            arc = path[u]
            self._left[arc] -= 1
            self._left[arc ^ 1] += 1
            u = self._to[arc ^ 1]

    def longest(self):
        dist, path = [0]+[None]*(len(self._links)-1), [-1]*len(self._links)
        for u, edges in enumerate(self._links):
            for arc in edges:
                if arc % 2:
                    continue
                v = self._to[arc]
                new = dist[u]+self._fee[arc]
                if dist[v] is None or new < dist[v]:
                    dist[v], path[v] = new, arc
        self._push(path)
        return dist

    def augment(self, fee):
        dist, path = [0]+[None]*(len(fee)-1), [-1]*len(fee)
        queue = [(0, 0)]
        while queue:
            d, u = heappop(queue)
            if d != dist[u]:
                continue
            for arc in self._links[u]:
                if not self._left[arc]:
                    continue
                v = self._to[arc]
                cost = self._fee[arc]+fee[u]-fee[v]
                if cost < 0:
                    raise ArithmeticError("negative reduced arc")
                if dist[v] is None or d+cost < dist[v]:
                    dist[v], path[v] = d+cost, arc
                    heappush(queue, (dist[v], v))
        self._push(path)
        return dist[-1]+fee[-1]

    def take(self):
        """Destructively extract terminals paid for by one final path."""
        u, chain = 0, []
        while u != len(self._links)-1:
            for arc in self._links[u]:
                if arc % 2 == 0 and self._left[arc ^ 1]:
                    self._left[arc ^ 1] -= 1
                    if self._fee[arc]:
                        chain.append(u//2)
                    u = self._to[arc]
                    break
            else:
                raise ArithmeticError("broken path")
        return tuple(chain)


def pair(incoming, terminals, *, stats=None):
    """Partition the designated events into two long chains and leftover singletons."""
    targets = set(terminals)
    if any(v < 0 or v >= len(incoming) for v in targets):
        raise ValueError("unknown designated terminal")
    sink = len(incoming)*2+1
    graph = _Paths(sink+1)
    graph.add(0, sink)
    for v, prev in enumerate(incoming):
        left = 2*v+1
        graph.add(0, left)
        graph.add(left, left+1)
        graph.add(left+1, sink)
        if v in targets:
            graph.add(left, left+1, True)
        for u in prev:
            if not 0 <= u < v:
                raise ValueError("events must have a topological numbering")
            graph.add(2*u+2, left)
    fees = graph.longest()
    second = graph.augment(fees)
    first, other = graph.take(), graph.take()
    total = len(first)+len(other)
    if total != -(fees[-1]+second):
        raise ArithmeticError("covered count and flow objective disagree")
    remainder = targets.difference(first, other)
    if stats is not None:
        stats.update(longest=-fees[-1], covered=total, singletons=len(remainder))
    return (first, other)+tuple((u,) for u in sorted(remainder))
