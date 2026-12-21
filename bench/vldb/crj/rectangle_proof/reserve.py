"""Matching probes plus one-sided reservations on an implicit weighted product.

This is a small-input verifier. It obtains individual revealed events from
immutable tapes and never consults a future location to choose an advance.
"""
from dataclasses import dataclass

from .walks import term


MAX = (1 << 64) - 1


def _credit(total, weight, mass):
    if mass > (MAX - total) // weight:
        raise OverflowError
    return total + weight * mass


def _factor(entries):
    result = {}
    previous = -1
    for key, value in entries:
        if term(key) <= previous or type(value) is not int or not 1 <= value <= MAX:
            raise ValueError("expected strictly increasing keys and positive u64 masses")
        previous = key
        result[key] = value
    return result


def matching(left, right, plus):
    """A maximum matching in a rectangle minus free star identities."""
    size = min(len(left), len(right))
    if not size:
        return []
    sources, targets = list(left), list(right)
    if not plus:
        collisions = [i for i in range(size) if sources[i] == targets[i]]
        if len(collisions) > 1:
            saved = targets[collisions[0]]
            for a, b in zip(collisions, collisions[1:]):
                targets[a] = targets[b]
            targets[collisions[-1]] = saved
        elif collisions:
            i = collisions[0]
            if size > 1:
                j = (i + 1) % size
                targets[i], targets[j] = targets[j], targets[i]
            elif len(sources) > 1:
                sources[0] = sources[1]
            elif len(targets) > 1:
                targets[0] = targets[1]
            else:
                return []
    return list(zip(sources, targets))


class _Visible:
    def __init__(self, path, domain):
        self._tape = iter(path.events)
        self._length = len(path.events)
        self._domain = domain
        self._paid = 0
        self.done = False
        self.label = None
        self.reached = set()

    def take(self):
        _, vertex = next(self._tape)
        self._paid += 1
        self.done = self._paid == self._length
        if vertex is not None:
            self.reached.add(vertex)
            if self.label is None and vertex not in self._domain:
                self.label = vertex
        return vertex


@dataclass
class Result:
    count: int | None = None
    failure: str | None = None
    events: int = 0
    edges: int = 0
    matched: int = 0
    probes: int = 0
    reserved: int = 0
    redeemed: int = 0
    explicit: int = 0
    runs: int = 0
    bulk: int = 0


class _Limit(Exception):
    pass


class _Product:
    def __init__(self, graph, rows, columns, plus, inverse, model, result, budget):
        self._graph = graph
        self._plus = plus
        self._model = model
        self._result = result
        self._budget = budget
        domain = rows.keys() | columns.keys()
        self._left = {s: _Visible(graph.route(int(inverse), s), domain) for s in rows}
        self._right = {t: _Visible(graph.route(int(not inverse), t), domain) for t in columns}
        self._reservations = set()

    def _answer(self, s, t):
        free = self._graph.free(s, t, self._plus)
        if free is not None:
            return free
        f, r = self._left[s], self._right[t]
        if t in f.reached or s in r.reached:
            return True
        if self._model == "first" and f.label is not None and f.label == r.label:
            return True
        if self._model == "meeting" and not f.reached.isdisjoint(r.reached):
            return True
        if f.done or r.done:
            return False
        return None

    def _advance(self, cursor):
        if self._budget is not None and self._result.events == self._budget:
            raise _Limit
        v = cursor.take()
        self._result.events += 1
        self._result.edges += v is not None
        return v

    def _redeem(self, t):
        value = self._advance(self._right[t])
        if (t, value) not in self._reservations:
            return False
        self._reservations.remove((t, value))
        self._result.redeemed += 1
        return True

    def prepare(self, rows, columns, policy):
        if policy == "plain" or not self._graph.known:
            return
        pivots = matching(rows, columns, self._plus)
        for s, t in pivots:
            self._advance(self._left[s])
            self._advance(self._right[t])
        self._result.matched = len(pivots)
        if policy == "matched":
            return
        anchors = [t for _, t in pivots[:2]]
        touched = {s for s, _ in pivots}
        for s in rows:
            if s in touched:
                continue
            t = next((t for t in anchors if self._plus or s != t), None)
            if t is None or self._answer(s, t) is not None:
                continue
            self._advance(self._left[s])
            self._result.probes += 1
            if self._answer(s, t) is True:
                if policy == "reserve":
                    self._reservations.add((t, s))
                    self._result.reserved += 1
            else:
                # Absorb old prepaid discoveries before pairing this probe
                # with the first still-unassigned reverse event.
                while self._redeem(t):
                    pass

    def _decide(self, s, t):
        while (answer := self._answer(s, t)) is None:
            if not self._redeem(t):
                self._advance(self._left[s])
        return answer

    def count(self, rows, columns):
        # Freeze contiguous label runs once. Later progress can introduce
        # new witnesses, but never invalidates a previously known label.
        ordered = list(columns)
        groups = []
        for i, t in enumerate(ordered):
            label = self._right[t].label if self._model != "direct" else None
            if not groups or label != groups[-1][0]:
                groups.append([label, i, 0, 0])
            groups[-1][2] += 1
            groups[-1][3] = min(MAX + 1, groups[-1][3] + columns[t])
        total = 0
        for s, weight in rows.items():
            for label, first, size, mass in groups:
                if label is not None and self._left[s].label == label:
                    total = _credit(total, weight, mass)
                    self._result.runs += 1
                    self._result.bulk += size
                else:
                    for index in range(first, first + size):
                        t = ordered[index]
                        if self._decide(s, t):
                            total = _credit(total, weight, columns[t])
                        self._result.explicit += 1
        return total


def evaluate(graph, sources, targets, *, model="first", policy="reserve",
             plus=True, inverse=False, transpose=False, budget=None):
    """No partial scalar survives either overflow or event-budget exhaustion."""
    if model not in ("first", "meeting", "direct") or policy not in ("plain", "matched", "reserve", "unreserved"):
        raise ValueError("unknown proof model or scheduling policy")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("invalid event budget")
    rows, columns = _factor(sources), _factor(targets)
    if transpose:
        rows, columns, inverse = columns, rows, not inverse
    result = Result()
    if not rows or not columns:
        result.count = 0
        return result
    experiment = _Product(graph, rows, columns, plus, inverse, model, result, budget)
    try:
        experiment.prepare(rows, columns, policy)
        result.count = experiment.count(rows, columns)
    except _Limit:
        result.failure = "budget"
    except OverflowError:
        result.failure = "overflow"
    return result
