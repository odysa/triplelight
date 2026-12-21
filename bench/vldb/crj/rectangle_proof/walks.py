"""Immutable prefix tables built from graph inputs, without executor code."""
from collections import defaultdict, deque
from dataclasses import dataclass


def term(v):
    if type(v) is not int or not 0 <= v < 1 << 64:
        raise ValueError("expected an unsigned term ID")
    return v


@dataclass
class Route:
    root: int
    events: list
    arrival: dict
    sole_pending: list

    def done(self, length):
        return length == len(self.events)

    def reaches(self, goal, length):
        return self.arrival.get(goal, length + 1) <= length


def _expand(root, side, edges):
    queue = deque([root])
    log, first, sole = [], {}, [root]
    while queue:
        vertex = queue[0]
        previous = None
        for v in edges.get(vertex, ()):
            log.append(((side, vertex, previous), v))
            if v not in first:
                first[v] = len(log)
                if v != root:
                    queue.append(v)
            sole.append(queue[0] if len(queue) == 1 else None)
            previous = v
        log.append(((side, vertex, previous), None))
        queue.popleft()
        sole.append(queue[0] if len(queue) == 1 else None)
    return Route(root, log, first, sole)


class Snapshot:
    """One fixed, directed relation plus the active graph domain."""

    def __init__(self, nodes, arcs, *, known=True):
        self.nodes = frozenset(map(term, nodes))
        self.known = known
        self._edges = defaultdict(list), defaultdict(list)
        self._routes = {}
        if type(known) is not bool:
            raise ValueError("predicate availability must be Boolean")
        for s, t in sorted(set((term(s), term(t)) for s, t in arcs)):
            if not known or s not in self.nodes or t not in self.nodes:
                raise ValueError("invalid edge or inactive endpoint")
            self._edges[0][s].append(t)
            self._edges[1][t].append(s)

    def free(self, s, t, plus):
        if not plus and s == t:
            return s in self.nodes
        return None if self.known else False

    def stream(self, side, root):
        """A lazy BFS for online tests, separate from the complete prefix tables."""
        pending = deque([root])
        reached = {root}
        while pending:
            u = pending.popleft()
            for v in self._edges[side].get(u, ()):
                if v not in reached:
                    pending.append(v)
                    reached.add(v)
                yield v, False
            yield None, not pending

    def first(self, side, root):
        values = self._edges[side].get(root)
        return values[0] if values else None

    def exhaustion(self, side, root, cap):
        """Length if complete within cap, with no inspection past that cap."""
        current = deque([root])
        seen = {root}
        consumed = 0
        while current:
            u = current.popleft()
            values = iter(self._edges[side].get(u, ()))
            while consumed < cap:
                v = next(values, None)
                if v is None:
                    break
                consumed += 1
                if v not in seen:
                    current.append(v)
                    seen.add(v)
            if consumed == cap:
                return None
            consumed += 1
        return consumed

    def route(self, side, root):
        key = side, root
        if key not in self._routes:
            self._routes[key] = _expand(root, side, self._edges[side])
        return self._routes[key]

    def paths(self, s, t, inverse):
        return self.route(int(inverse), s), self.route(int(not inverse), t)

    def closure(self, starts, plus, inverse):
        # Repeated relational composition. No dependence on prefix timing.
        edges = self._edges[int(inverse)]
        result = {}
        for root in starts:
            reachable = {root} if not plus and root in self.nodes else set()
            fresh = {root}
            while fresh:
                fresh = {v for u in fresh for v in edges.get(u, ())} - reachable
                reachable.update(fresh)
            result[root] = reachable
        return result


def verdict(left, right, x, y, meeting):
    if left.reaches(right.root, x):
        return "forward", True
    if right.reaches(left.root, y):
        return "reverse", True
    if left.done(x) or right.done(y):
        return "exhaust", False
    if meeting:
        for vertex, depth in left.arrival.items():
            if depth <= x and right.reaches(vertex, y):
                return "meet", True
    return None
