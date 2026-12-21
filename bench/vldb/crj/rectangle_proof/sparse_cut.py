"""Exact retained-prefix oracle on a rectangle via sparse first-contact failures."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from ..oracle.cut import Allocation, Certificate, _Flow
from . import contacts
from .reserve import _factor, matching


class _Tape:
    def __init__(self, stream, domain):
        self._stream = stream
        self._domain = domain
        self.length = 0
        self.arrival = {}
        self.exterior = None
        self.first = self.take()

    def take(self):
        value, self.done = next(self._stream)
        self.length += 1
        if value is not None:
            self.arrival.setdefault(value, self.length)
            if self.exterior is None and value not in self._domain:
                self.exterior = value
        return value

    def settle(self, goals, cap):
        pending = set(goals).difference(self.arrival)
        while pending and not self.done and (cap is None or self.length < cap):
            pending.discard(self.take())
        return self.length


class _Axis:
    def __init__(self, graph, keys, other, plus, direction):
        self.keys = keys
        self.domain = keys.keys() | other.keys()
        self.tapes = {v: _Tape(graph.stream(int(direction), v), self.domain) for v in keys
                      if graph.known and len(other) > (not plus and v in other)}
        self.live = {v: tape.first for v, tape in self.tapes.items() if tape.first is not None}
        self.hard = defaultdict(set)
        self.miss = defaultdict(set)
        self.credits = Counter()
        self.marked = set()
        self.caps = {}
        self.sole = defaultdict(list)
        self.residual = []

    def settle(self):
        return sum(tape.settle(self.hard[v], self.caps.get(v)) for v, tape in self.tapes.items())

    def mark(self, opposite, plus):
        for s in self.live:
            first = None
            for t, reached in opposite.live.items():
                if reached == s or not plus and s == t or t in self.miss[s]:
                    continue
                if first is not None:
                    break
                # Either buy s's first token or reach s in t's tape after
                # its own first event. The proof only involves these roles.
                self.marked.add(s)
                self.credits[s] += 1
                opposite.credits[t] += 1
                first = t
            else:
                if first is not None:
                    opposite.sole[first].append(s)
        self.residual = [s for s in self.tapes if s not in self.marked]

    def _without(self, v, other, plus):
        # Removing v unmarks precisely its sole witnesses on the other
        # shore. A rectangle's residual matching changes by counts alone,
        # except for an equal-ID singleton under star.
        lost = self.sole.get(v, ())
        marks = len(self.marked) + len(other.marked) - (v in self.marked) - len(lost)
        a = len(self.residual) - (v not in self.marked)
        b = len(other.residual) + len(lost)
        if not plus and a == b == 1:
            x = next(s for s in self.residual if s != v)
            y = (lost or other.residual)[0]
            if x == y:
                return marks
        return marks + min(a, b)

    def bound(self, other, upper, lower, plus, delete):
        for v, tape in self.tapes.items():
            level = min(upper, self.credits[v] + upper - lower)
            if delete:
                tight = upper - self._without(v, other, plus)
                if tight > level:
                    raise ArithmeticError("deleting a role weakened its cap")
                level = tight
            if level < tape.length:
                raise ArithmeticError("feasible solution exceeded charge cap")
            self.caps[v] = level

    def lengths(self):
        return sum(tape.length for tape in self.tapes.values())

    def extend(self, opposite, budget):
        if len(opposite.live) == len(opposite.tapes):
            return
        cost = self.lengths()
        for v, tape in self.tapes.items():
            while not tape.done and tape.length < self.caps.get(v, budget) and cost <= 2 * budget:
                tape.take()
                cost += 1
            if cost > 2 * budget:
                return


def _hard(left, right, plus, model):
    groups = contacts.Buckets(right.live, left.domain, plus, model)
    pairs = []
    for s, hit in left.live.items():
        for t in groups.exceptions(s, hit):
            pairs.append((s, t))
            left.hard[s].add(t)
            right.hard[t].add(s)
    return pairs


def _paired(a, b, s, t, model):
    if model == "meeting" and not a.arrival.keys().isdisjoint(b.arrival.keys()):
        return True
    while True:
        if t in a.arrival or s in b.arrival:
            return True
        if model == "first" and a.exterior is not None and a.exterior == b.exterior:
            return True
        if a.done or b.done:
            return False
        x, y = a.take(), b.take()
        if model == "meeting" and (x in b.arrival or y in a.arrival):
            return True


def _service(left, right, pairs, plus, model):
    for s, t in pairs:
        if not _paired(left.tapes[s], right.tapes[t], s, t, model):
            left.miss[s].add(t)
            right.miss[t].add(s)
    upper = left.lengths() + right.lengths()
    left.mark(right, plus)
    right.mark(left, plus)
    residual = matching(left.residual, right.residual, plus)
    for s, t in residual:
        left.credits[s] += 1
        right.credits[t] += 1
    lower = len(left.marked) + len(right.marked) + len(residual)
    return lower, upper


def _caps(left, right, pairs, plus, model, delete):
    lower, upper = _service(left, right, pairs, plus, model)
    left.bound(right, upper, lower, plus, delete)
    right.bound(left, upper, lower, plus, delete)
    return lower, upper


def _proof(a, b, s, t, model, positive):
    for tape, goal in ((a, t), (b, s)):
        if (tape.done or goal in tape.arrival) and (goal in tape.arrival) != positive:
            raise ArithmeticError("inconsistent hard-pair sign")
    # One past a clipped tape denotes a false threshold.
    x = a.arrival.get(t, a.length + int(not a.done))
    y = b.arrival.get(s, b.length + int(not b.done))
    if not positive:
        return Certificate.witnesses(x, y)
    meetings = ()
    if model == "meeting":
        meetings = ((a.arrival[w], b.arrival[w]) for w in a.arrival.keys() & b.arrival.keys())
    elif model == "first" and a.exterior is not None and a.exterior == b.exterior:
        meetings = ((a.arrival[a.exterior], b.arrival[b.exterior]),)
    return Certificate.witnesses(x, y, meetings)


def _forced(side, opposite, plus, levels=None):
    # A non-exhausted role cannot serve an omitted partner unless it
    # has reached that partner. Count only observed exceptions.
    open_roles = set()
    hit = Counter()
    for s, tape in side.tapes.items():
        size = tape.length if levels is None else levels[s]
        if not tape.done or size < tape.length:
            open_roles.add(s)
            for t, depth in tape.arrival.items():
                if depth <= size and t in opposite.tapes and (plus or t != s):
                    hit[t] += 1
    return {t for t in opposite.tapes
            if hit[t] < len(open_roles) - (not plus and t in open_roles)}


class _Network:
    def __init__(self, left, right, plus, budget, certs, compressed):
        self.net = _Flow()
        self._src, self._dst = self.net.node(), self.net.node()
        self._inf = budget + 1
        self._plus = plus
        self._compressed = compressed
        self._fixed = _forced(right, left, plus), _forced(left, right, plus)
        marks = defaultdict(set), defaultdict(set)
        for (s, t), cell in certs.items():
            for x, y in cell.clauses():
                if x <= left.tapes[s].length:
                    marks[0][s].add(x)
                if y <= right.tapes[t].length:
                    marks[1][t].add(y)
        self._levels = (self._chains(left, right, False, marks[0]),
                        self._chains(right, left, True, marks[1]))
        self._ordinary(left, right, False)
        self._ordinary(right, left, True)

    def _imply(self, a, b, reverse):
        if reverse:
            self.net.arc(b, a, self._inf)
        else:
            self.net.arc(a, b, self._inf)

    def _direct(self, tape, s, side, opposite, reverse):
        for t, depth in tape.arrival.items():
            if t in opposite.live and (self._plus or t != s):
                if self._compressed and (t in self._fixed[not reverse] or t in side.hard[s]):
                    continue
                yield t, depth

    def _chains(self, side, opposite, reverse, marks):
        levels = {}
        for v, tape in side.tapes.items():
            if self._compressed:
                needed = marks[v]
                needed.add(1)
                if tape.done:
                    needed.add(tape.length)
                needed.update(k for _, k in self._direct(tape, v, side, opposite, reverse))
                ordered = sorted(needed)
            else:
                ordered = range(1, tape.length + 1)
            nodes = levels[v] = {}
            prior = 0
            for length in ordered:
                x = nodes[length] = self.net.node()
                if reverse:
                    self.net.arc(x, self._dst, length - prior)
                else:
                    self.net.arc(self._src, x, length - prior)
                if prior:
                    self._imply(nodes[prior], x, reverse)
                prior = length
            if v in self._fixed[reverse]:
                self._imply(nodes[1], self._dst if not reverse else self._src, reverse)
        return levels

    def _prefixes(self, keys, reverse):
        nodes = self._levels[not reverse]
        prefixes = []
        for t in keys:
            first = nodes[t][1]
            if prefixes:
                head = self.net.node()
                self._imply(head, prefixes[-1], reverse)
                self._imply(head, first, reverse)
                first = head
            prefixes.append(first)
        return prefixes

    def _ordinary(self, side, opposite, reverse):
        # An omitted empty role forces every incident counterpart to exhaust.
        # Represent all such implications by two shared chains per direction.
        empty = [t for t in opposite.tapes if t not in opposite.live
                 and not (self._compressed and t in self._fixed[not reverse])]
        before = self._prefixes(empty, reverse)
        after = self._prefixes(reversed(empty), reverse)[::-1]
        position = {} if self._plus else {t: i for i, t in enumerate(empty)}
        own, other = self._levels[reverse], self._levels[not reverse]
        absent = self._dst if reverse else self._src
        for s, tape in side.tapes.items():
            full = own[s][tape.length] if tape.done else absent
            i = position.get(s, len(empty))
            if i:
                self._imply(full, before[i - 1], reverse)
            if i + 1 < len(empty):
                self._imply(full, after[i + 1], reverse)
            for t, depth in self._direct(tape, s, side, opposite, reverse):
                self._imply(own[s][depth], other[t][1], reverse)

    def solve(self, left, right, certs):
        for (s, t), cert in certs.items():
            for x, y in cert.clauses():
                a, b = self._levels[0][s], self._levels[1][t]
                self._imply(a.get(x, self._src), b.get(y, self._dst), False)
        cost, shore = self.net.cut(self._src, self._dst)
        if cost >= self._inf:
            raise ArithmeticError("cut broke a hard obligation")
        allocation = []
        for side, direction in enumerate((left, right)):
            vector = dict.fromkeys(direction.keys, 0)
            for v, chain in self._levels[side].items():
                for length, node in chain.items():
                    if shore[node] == bool(side):
                        vector[v] = length
            allocation.append(vector)
        result = Allocation(*allocation)
        result.check(certs)
        if cost != result.cost:
            raise ArithmeticError("invalid projected cut cost")
        return result


@dataclass(frozen=True)
class Report:
    roles: int
    cells: int
    exceptions: int
    clauses: int
    count: int
    optimum: int
    baseline: int
    packing: int
    capped: int
    events_read: int
    vertices: int
    arcs: int


def _start(graph, sources, targets, plus, inverse, model):
    if model not in ("direct", "first", "meeting"):
        raise ValueError("unknown proof model")
    a, b = _factor(sources), _factor(targets)
    left = _Axis(graph, a, b, plus, inverse)
    right = _Axis(graph, b, a, plus, not inverse)
    return left, right, _hard(left, right, plus, model)


def _labels(graph, left, right, pairs, plus, model, adaptive):
    certs = {}
    excluded = Counter()
    clauses = 0
    for s, t in pairs:
        x, y = left.tapes[s], right.tapes[t]
        positive = t not in left.miss[s] if adaptive else t in x.arrival
        cell = certs[s, t] = _proof(x, y, s, t, model, positive)
        clauses += len(cell.points) - 1
        if not positive:
            excluded[s] += right.keys[t]
    count = contacts.scalar(graph, left.keys, right.keys, left.live, right.live, plus, excluded)
    return certs, count, clauses


def _finish(graph, left, right, pairs, plus, model, compressed, bounds):
    if bounds is None:
        lower = 0
        baseline = left.settle() + right.settle()
    else:
        lower, baseline = bounds
        left.settle()
        right.settle()
    certs, count, clauses = _labels(graph, left, right, pairs, plus, model, bounds is not None)
    left.extend(right, baseline)
    right.extend(left, baseline)
    network = _Network(left, right, plus, baseline, certs, compressed)
    result = network.solve(left, right, certs)
    roles = len(left.tapes) + len(right.tapes)
    capped = sum(not z.done and z.length == side.caps.get(v) for side in (left, right)
                 for v, z in side.tapes.items())
    amount = left.lengths() + right.lengths()
    if result.cost < lower or bounds is not None and amount > 2 * lower + roles * (baseline - lower):
        raise ArithmeticError("packing or horizon bound failed")
    report = Report(roles, len(left.keys) * len(right.keys), len(certs), clauses, count, result.cost,
                    baseline, lower, capped, amount, len(network.net.edges), len(network.net.to) // 2)
    return report, result


def solve(graph, sources, targets, *, plus=True, inverse=False, model="meeting",
          method="axis", compressed=True):
    """Return exact work, scalar and both proof vectors. Only hard pairs get staircases."""
    if method not in ("axis", "packing", "delete"):
        raise ValueError("unknown probing policy")
    problem = _start(graph, sources, targets, plus, inverse, model)
    bounds = None if method == "axis" else _caps(*problem, plus, model, method == "delete")
    return _finish(graph, *problem, plus, model, compressed, bounds)
