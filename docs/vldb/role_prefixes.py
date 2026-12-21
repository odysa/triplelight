"""Small, untimed reference for class-level reachability prefixes.

The inputs and cost model are those of bench.vldb.crj.oracle.graph.
The code explicitly constructs masked lists, complete profiles and cuts.
It does not measure the cost of opening a physical index.
"""

from collections import Counter
from dataclasses import dataclass

from bench.vldb.crj.oracle.cut import Certificate, minimum


@dataclass
class Tape:
    # A step returns a term ID or ends the list of an expansion class.
    steps: list
    hits: dict
    labels: dict


def _classes(domain, adj, attributes, opposite=None):
    """Number each class by the minimum ID having that complete signature."""
    leader = {}
    result = {}
    for v in sorted(domain):
        key = tuple(adj.get(v, ())), frozenset(attributes.get(v, ()))
        if opposite is not None and any(key):
            key = (*key, opposite[v])
        result[v] = leader.setdefault(key, v)
    return result


def _attributes(triples):
    outgoing, incoming = {}, {}
    for s, p, o in triples:
        outgoing.setdefault(s, set()).add((p, o))
        incoming.setdefault(o, set()).add((p, s))
    return outgoing, incoming


@dataclass(frozen=True)
class Mask:
    """Select first classes or joint cells. Only the seed must expand when dead."""

    cells: bool = False
    continuation: str = "charge"

    def _keep(self, row, tail, head, live, excluded, pins):
        seen, reached = set(), set()
        for x in row:
            token = (tail[x], head[x]) if self.cells else tail[x]
            keep = head[x] not in reached or (tail[x] in live and token not in seen)
            seen.add(token)
            reached.add(head[x])
            if pins and x not in excluded:
                pins -= 1
                keep = True
            if keep:
                yield x

    def lists(self, edges, other, tail, head, excluded, pins, reverse_lists):
        if self.continuation == "charge":
            live = set(tail.values())
        elif self.continuation == "global":
            live = {tail[x] for x in edges.keys() | other.keys()}
        elif self.continuation == "predicate":
            live = {tail[x] for x in edges}
        else:
            raise ValueError("expected charge, global or predicate")
        result = {}
        for leader in live:
            row = edges.get(leader, ())
            # Only negative controls request a changed order or fewer pins.
            ordered = reversed(row) if reverse_lists else row
            result[leader] = tuple(self._keep(ordered, tail, head, live, excluded, pins))
        return result


def _tape(root, rows, tail, head, excluded, seats):
    """The seed enters the queue without a positive arrival."""
    queue = [root]
    enqueued = {root}
    tape = Tape([], {}, {})
    for v in queue:
        for x in rows.get(v, ()):
            tape.steps.append((v, x))
            tape.hits.setdefault(head[x], len(tape.steps))
            if seats is None or (len(tape.labels) < seats and x not in excluded):
                tape.labels.setdefault(x, len(tape.steps))
            if tail[x] in rows and tail[x] not in enqueued:
                enqueued.add(tail[x])
                queue.append(tail[x])
        tape.steps.append((v, None))
    return tape


def _witnesses(f, r, bridge):
    if bridge is not None:
        for a, b in bridge:
            if b in f.hits and a in r.hits:
                yield f.hits[b], r.hits[a]
    else:
        for x, depth in f.labels.items():
            if x in r.labels:
                yield depth, r.labels[x]


def _histogram(weights, classes):
    result = Counter()
    for x, n in weights.items():
        result[classes[x]] += n
    return result


class Projection:
    """One deterministic batch. None means unrestricted meetings, 0 direct only."""

    def __init__(self, graph, pairs, *, plus=True, inverse=False, seats=None,
                 other_predicates=(), pins=None, reverse_lists=False, literal=False, mask=Mask(),
                 joint=False):
        if seats is not None and (type(seats) is not int or seats < 0):
            raise ValueError("seats must be a nonnegative integer or None")
        pairs = list(dict.fromkeys(pairs))
        excluded = {v for pair in pairs for v in pair}
        domain = graph.nodes | excluded
        outgoing, incoming = _attributes(other_predicates)
        if inverse:
            outgoing, incoming = incoming, outgoing
        adj, back = graph.orient(inverse)
        self.source = _classes(domain, adj, outgoing)
        self.target = _classes(domain, back, incoming)
        if joint:
            # Active fibers use the common refinement. The absent role has no expansion.
            s, o = self.source, self.target
            self.source = _classes(domain, adj, outgoing, o)
            self.target = _classes(domain, back, incoming, s)
        if pins is None:
            pins = seats or 0
        if type(pins) is not int or pins < 0:
            raise ValueError("expected a nonnegative pin count")

        forward = mask.lists(adj, outgoing, self.source, self.target, excluded, pins, reverse_lists)
        reverse = mask.lists(back, incoming, self.target, self.source, excluded, pins, reverse_lists)
        bridge = None
        if seats is None and not literal:
            bridge = {self.key(x, x) for x in graph.nodes}
        self.forward, self.reverse = {}, {}
        self.certs, self.answers = {}, {}
        self.known, self.plus, self.active = graph.known, plus, graph.nodes
        for s, t in pairs:
            free = graph.free(s, t, plus)
            if free is not None:
                self.answers[s, t] = free
                continue
            a, b = self.key(s, t)
            if a not in self.forward:
                self.forward[a] = _tape(a, forward, self.source, self.target, excluded, seats)
            if b not in self.reverse:
                self.reverse[b] = _tape(b, reverse, self.target, self.source, excluded, seats)
            f, r = self.forward[a], self.reverse[b]
            if (b in f.hits) != (a in r.hits):
                raise ArithmeticError("projected directions disagree")
            self.answers[s, t] = b in f.hits
            if (a, b) not in self.certs:
                self.certs[a, b] = Certificate.witnesses(
                    f.hits.get(b, len(f.steps)), r.hits.get(a, len(r.steps)),
                    _witnesses(f, r, bridge))

    def key(self, s, t):
        return self.source[s], self.target[t]

    def folded_count(self, left, right):
        """Call on a batch containing the complete positive-weight product."""
        excluded = Counter()
        answer = 0
        if not self.plus:
            for x in left.keys() & right.keys():
                value = left[x] * right[x]
                excluded[self.key(x, x)] += value
                if x in self.active:
                    answer += value
        if not self.known:
            return answer
        rows = _histogram(left, self.source)
        cols = _histogram(right, self.target)
        for a, n in rows.items():
            for b, m in cols.items():
                weight = n * m - excluded[a, b]
                if weight:
                    if (a, b) not in self.certs:
                        raise ValueError("incomplete product")
                    if b in self.forward[a].hits:
                        answer += weight
        return answer


def paired(certs):
    """Execute the first unresolved class pair in insertion order."""
    left, right = Counter(), Counter()
    for (s, t), cert in certs.items():
        while not cert.decided(left[s], right[t]):
            left[s] += 1
            right[t] += 1
    return sum(left.values()) + sum(right.values())


def costs(certs):
    optimum = minimum(certs).cost
    paid = paired(certs)
    if not optimum <= paid <= 2 * optimum:
        raise ArithmeticError("paired bound failed")
    return optimum, paid
