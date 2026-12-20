"""Offline, complete deterministic BFS and independent online event cursors."""
from collections import defaultdict, deque
from dataclasses import dataclass

from .cut import Certificate, FREE


class LimitExceeded(Exception):
    """An explicit oracle sampling limit, never a feasibility or correctness result."""


def identifier(value):
    if type(value) is not int or not 0 <= value < 1 << 64:
        raise ValueError("expected an unsigned 64-bit ID")
    return value


def pairs(rows):
    if not isinstance(rows, (list, tuple)):
        raise ValueError("expected a list of endpoint pairs")
    result = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError("expected two endpoints")
        result.append((identifier(row[0]), identifier(row[1])))
    return result


class Graph:
    def __init__(self, nodes, edges, predicate_known=True):
        if type(predicate_known) is not bool:
            raise ValueError("expected a Boolean predicate flag")
        self.known = predicate_known
        self.nodes = frozenset(map(identifier, nodes))
        arcs = set(pairs(edges))
        if not self.known and arcs:
            raise ValueError("absent predicate has edges")
        forward, reverse = defaultdict(list), defaultdict(list)
        for s, t in sorted(arcs):
            if s not in self.nodes or t not in self.nodes:
                raise ValueError("edge endpoint absent from active graph nodes")
            forward[s].append(t)
            reverse[t].append(s)
        self.forward, self.reverse = dict(forward), dict(reverse)

    def orient(self, inverse):
        return (self.reverse, self.forward) if inverse else (self.forward, self.reverse)

    def free(self, s, t, plus):
        # This operator has two variable slots. A syntactic constant has
        # different zero-length semantics and is deliberately out of scope.
        if not plus and s == t:
            return s in self.nodes
        if not self.known:
            return False
        return None


@dataclass
class Profile:
    root: int
    length: int
    arrivals: dict

    def seen_at(self, vertex):
        return 0 if vertex == self.root else self.arrivals.get(vertex)


def complete(root, adjacency, budget):
    """Charge one event per edge and one per completed list, even an empty list."""
    queue = [root]
    arrivals = {}
    length = 0
    for v in queue:
        row = adjacency.get(v, ())
        if length + len(row) + 1 > budget:
            raise LimitExceeded("offline_events")
        for w in row:
            length += 1
            if w not in arrivals:
                arrivals[w] = length
                if w != root:
                    queue.append(w)
        length += 1
    return Profile(root, length, arrivals)


def meetings(left, right):
    # Endpoint meetings are already one-sided discoveries. Seed/seed is
    # never a proof of a nonempty cycle.
    for vertex, i in left.arrivals.items():
        if vertex != left.root and vertex != right.root:
            j = right.arrivals.get(vertex)
            if j is not None:
                yield i, j


@dataclass
class Batch:
    decisions: dict
    one_sided: dict
    meeting: dict
    work: int


def offline(graph, rows, plus, inverse, max_events=500_000, max_cells=1_000_000):
    """Build the exact offline model independently of the online execution."""
    successors, predecessors = graph.orient(inverse)
    forward, reverse = {}, {}
    verdicts, simple, joined = {}, {}, {}
    work = cells = 0
    for s, t in dict.fromkeys(rows):
        pair = s, t
        verdict = graph.free(s, t, plus)
        if verdict is not None:
            verdicts[pair] = verdict
            simple[pair] = joined[pair] = FREE
            continue
        for profiles, root, edges in ((forward, s, successors), (reverse, t, predecessors)):
            if root not in profiles:
                profiles[root] = complete(root, edges, max_events - work)
                work += profiles[root].length
        f, r = forward[s], reverse[t]
        reachable = t in f.arrivals
        if reachable != (s in r.arrivals):
            raise ArithmeticError("forward and reverse reachability disagree")
        verdicts[pair] = reachable
        a = f.arrivals.get(t, f.length)
        b = r.arrivals.get(s, r.length)
        simple[pair] = Certificate.witnesses(a, b)
        if reachable:
            cells += len(f.arrivals)
            if cells > max_cells:
                raise LimitExceeded("meeting_probes")
            joined[pair] = Certificate.witnesses(a, b, meetings(f, r))
        else:
            joined[pair] = simple[pair]
    return Batch(verdicts, simple, joined, work)


class Cursor:
    """Resumable reference cursor. It never looks beyond the next event."""

    def __init__(self, root, adjacency):
        self.root = root
        self.adjacency = adjacency
        self.pending = deque([root])
        self.arrived = set()
        self.offset = self.length = 0

    @property
    def done(self):
        return not self.pending

    def seen(self, v):
        return self.root == v or v in self.arrived

    def step(self):
        if self.done:
            raise ArithmeticError("cursor advanced past exhaustion")
        current = self.adjacency.get(self.pending[0], ())
        self.length += 1
        if self.offset == len(current):
            self.pending.popleft()
            self.offset = 0
            return None
        v = current[self.offset]
        self.offset += 1
        if v not in self.arrived:
            self.arrived.add(v)
            if v != self.root:
                self.pending.append(v)
        return v
