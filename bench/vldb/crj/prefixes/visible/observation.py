"""Force a directed graph from sorted posting prefixes and replay each schedule."""

from collections import deque
from dataclasses import dataclass

from ...oracle.graph import Cursor, Graph, LimitExceeded, pairs
from ...oracle.replay import check_trace, simulate
from ..capture import POLICIES
from ..refine import Budget
from ..report import check


def _observations(tape):
    """Recover the posting read by each event before checking against the forced graph."""
    roots = {}
    for _, _, _, role, root, _, value, _ in tape["events"]:
        if (role, root) not in roots:
            roots[role, root] = deque([root]), {root}, None
        queue, seen, previous = roots[role, root]
        check(role in ("f", "r") and queue, "invalid tape cursor")
        yield (role, queue[0], previous), value
        if value is None:
            queue.popleft()
        elif value not in seen:
            seen.add(value)
            queue.append(value)
        roots[role, root] = queue, seen, value


@dataclass
class Profile:
    """Complete forced stream. Only the first visible keys are determined in every completion."""

    keys: list
    arrivals: dict
    visible: int
    boundary: int
    pending: tuple

    @property
    def open(self):
        return self.visible < len(self.keys)

    def first(self, target):
        rank = self.arrivals.get(target)
        return rank if rank is not None and rank <= self.visible else None


class Observed:
    """A group must have one immutable predicate, orientation and ID assignment."""

    def __init__(self, tapes):
        self.cells = {}
        self.closed = set()
        self.last = {}
        arcs, nodes = set(), set()
        cap = Budget()
        for tape in tapes:
            check(tape["strategy"] in POLICIES and tape["inverse"] is False and tape["predicate_known"] is True
                  and type(tape["plus"]) is bool and tape["zero"] == [], "expected paid direct demands")
            check(0 < len(tape["events"]) <= cap.events and 0 < len(tape["pairs"]) <= cap.pairs,
                  "outside small tape limit")
            for s, t in pairs(tape["pairs"]):
                nodes.update((s, t))
            for key, value in _observations(tape):
                role, vertex, _ = key
                check(self.cells.setdefault(key, value) == value, "inconsistent observations")
                if value is None:
                    self.closed.add((role, vertex))
                else:
                    self.last[role, vertex] = max(value, self.last.get((role, vertex), -1))
                    nodes.add(value)
                    arcs.add((vertex, value) if role == "f" else (value, vertex))
        self.graph = Graph(nodes, list(arcs))
        self._distance = {}
        self._remaining = cap.extra_events
        self._profiles = {}
        self._replay(self.graph, tapes)

    @staticmethod
    def _replay(graph, tapes):
        for tape in tapes:
            expected = simulate(graph, map(tuple, tape["pairs"]), tape["plus"], False, tape["strategy"])
            check_trace(expected, tape)

    def _adjacency(self, role):
        return self.graph.forward if role == "f" else self.graph.reverse

    def profile(self, role, root):
        if (role, root) in self._profiles:
            return self._profiles[role, root]
        cursor = Cursor(root, self._adjacency(role))
        keys, arrivals = [], {}
        previous = visible = boundary = None
        pending = ()
        while not cursor.done:
            if not self._remaining:
                raise LimitExceeded("forced profile inspection limit")
            self._remaining -= 1
            key = role, cursor.pending[0], previous
            if visible is None and key not in self.cells:
                visible = cursor.length
                pending = tuple(cursor.pending)
            keys.append(key)
            previous = cursor.step()
            if previous is None:
                if visible is not None and boundary is None:
                    boundary = cursor.length
            else:
                arrivals.setdefault(previous, cursor.length)
        p = Profile(keys, arrivals, len(keys) if visible is None else visible, boundary or len(keys), pending)
        self._profiles[role, root] = p
        return p

    def _open_distance(self, role, vertex):
        """Distance from vertex to the nearest unclosed posting, in the supplied orientation."""
        if (role, vertex) not in self._distance:
            seen, queue = {vertex}, [(vertex, 0)]
            for v, depth in queue:
                if (role, v) not in self.closed:
                    break
                for w in self._adjacency(role).get(v, ()):
                    if w not in seen:
                        seen.add(w)
                        queue.append((w, depth + 1))
            else:
                depth = None  # Every possible suffix has a closed transpose posting.
            self._distance[role, vertex] = depth
        return self._distance[role, vertex]

    def lower_arrival(self, p, target):
        """A hidden final edge must enter the open boundary of the transpose."""
        role, _, previous = p.keys[p.visible]
        reverse = "r" if role == "f" else "f"
        depth = self._open_distance(reverse, target)
        rank = p.arrivals.get(target, len(p.keys) + 1)
        if depth is not None:
            rank = min(rank, 2 * depth + 1) if target in p.arrivals else 2 * depth + 1
        # Every still pending list precedes any newly enqueued vertex.
        cost = p.visible
        for v in p.pending:
            row = self._adjacency(role).get(v, ())
            remaining = [w for w in row if previous is None or previous < w]
            possible = ((role, v) not in self.closed and (reverse, target) not in self.closed
                        and target > self.last.get((role, v), -1) and v > self.last.get((reverse, target), -1))
            if (previous is None or previous < target) and (target in row or possible):
                cost += sum(w < target for w in remaining)
                break
            cost += len(remaining) + 1
            previous = None
        return max(rank, cost + 1)

    def blockable(self, work):
        """Enough disjoint unsigned labels to obstruct all first unknown probes at once."""
        frontiers = {p.keys[p.visible] for p in self._profiles.values() if p.open}
        need = (work + 1) * len(frontiers) + len(self.graph.nodes)
        for role, v, previous in frontiers:
            start = 0 if previous is None else previous + 1
            row = self._adjacency(role).get(v, ())
            stop = next((w for w in row if w >= start), 1 << 64)
            if stop - start < need:
                return False
        return True

    def extra_predecessor(self, tapes):
        """Try one fresh source at a shared, unobserved, forced-empty reverse posting."""
        shared = None
        for tape in tapes:
            open_lists = set()
            for _, t in tape["pairs"]:
                p = self.profile("r", t)
                if p.open:
                    open_lists.add(p.keys[p.visible][1])
            if open_lists:
                shared = open_lists if shared is None else shared & open_lists
        fresh = max(self.graph.nodes) + 1
        candidates = [v for v in shared or () if v not in self.graph.reverse and ("r", v) not in self.closed]
        if not candidates or fresh >= 1 << 64:
            return None
        arcs = [(s, t) for s, row in self.graph.forward.items() for t in row]
        arcs.append((fresh, min(candidates)))
        graph = Graph(self.graph.nodes | {fresh}, arcs)
        self._replay(graph, tapes)
        return graph
