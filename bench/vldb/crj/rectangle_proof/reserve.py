"""Matching probes plus one-sided reservations on an implicit weighted product.

Advances use lazy BFS streams. The online scheduler never reads a future
posting to choose its next root.
"""
from collections import Counter, OrderedDict
from dataclasses import dataclass

from . import contacts
from .walks import term


MAX = (1 << 64) - 1


_UNOPENED = object()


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
    def __init__(self, stream, domain):
        self._stream = stream
        self.first = _UNOPENED
        self._domain = domain
        self.done = False
        self.label = None
        self.reached = set()

    def take(self):
        vertex, self.done = next(self._stream)
        if self.first is _UNOPENED:
            self.first = vertex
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


@dataclass
class ContactResult(Result):
    certified: bool = False


@dataclass
class LiveResult(ContactResult):
    anchor_visits: int = 0
    unopened: int = 0


class GroupedResult(LiveResult):
    """The grouped policy can credit partial rows on a first-contact miss."""


class _Limit(Exception):
    pass


class _Product:
    def __init__(self, graph, rows, columns, plus, inverse, model, result, budget):
        self._graph = graph
        self._plus = plus
        self._model = model
        self._result = result
        self._budget = budget
        domain = self._domain = rows.keys() | columns.keys()
        self._left = {s: _Visible(graph.stream(int(inverse), s), domain) for s in rows}
        self._right = {t: _Visible(graph.stream(int(not inverse), t), domain) for t in columns}
        self._reservations = set()
        self._sample = None
        self._active = None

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

    def _live_anchor(self, s):
        for t in self._active:
            self._result.anchor_visits += 1
            if (self._plus or s != t) and s not in self._right[t].reached:
                return t
        self._result.unopened += 1
        return None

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
        if policy in ("contact", "live", "groups") and all(
                cursor.first is not _UNOPENED or (not self._plus and len(rows) == 1 and t in rows)
                for t, cursor in self._right.items()):
            live = {t: cursor.first for t, cursor in self._right.items()
                    if cursor.first is not _UNOPENED and cursor.first is not None}
            if policy in ("live", "groups"):
                self._active = OrderedDict.fromkeys(live)
            else:
                self._sample = contacts.representatives(live)
        anchors = [t for _, t in pivots[:2]]
        touched = {s for s, _ in pivots}
        for s in rows:
            if s in touched:
                continue
            if self._active is not None:
                t = self._live_anchor(s)
            elif self._sample is None:
                t = next((t for t in anchors if self._plus or s != t), None)
            else:
                t = contacts.anchor(self._sample, s, self._plus)
            if t is None or self._answer(s, t) is not None:
                continue
            self._advance(self._left[s])
            self._result.probes += 1
            if self._answer(s, t) is True:
                if policy != "unreserved":
                    self._reservations.add((t, s))
                    self._result.reserved += 1
            else:
                # Absorb old prepaid discoveries before pairing this probe
                # with the first still-unassigned reverse event.
                while self._redeem(t):
                    pass
                if self._active is not None and self._right[t].done:
                    del self._active[t]

    def _decide(self, s, t):
        while (answer := self._answer(s, t)) is None:
            if not self._redeem(t):
                self._advance(self._left[s])
        return answer

    def _certificate(self, rows, columns):
        if self._sample is None and self._active is None:
            return None
        known = {}
        untouched = set()
        included = set()
        for s, cursor in self._left.items():
            if cursor.first is _UNOPENED:
                if self._active is not None:
                    untouched.add(s)
                    continue
                # With no eligible anchor every live target has a direct
                # first hit or is the row's free identity. A pivot that
                # became known later has no such guarantee.
                if contacts.anchor(self._sample, s, self._plus) is not None:
                    return None
                included.add(s)
            elif cursor.first is not None:
                known[s] = cursor.first
                included.add(s)
        right = {t: cursor.first for t, cursor in self._right.items()
                 if cursor.first is not _UNOPENED and cursor.first is not None}
        excluded = Counter()
        if not contacts.covered(known, right, Counter(right.values()),
                                self._plus, self._model, self._domain):
            if not isinstance(self._result, GroupedResult):
                return None
            buckets = contacts.Buckets(right, self._domain, self._plus, self._model)
            for s, hit in known.items():
                for t in buckets.exceptions(s, hit):
                    self._result.explicit += 1
                    if not self._decide(s, t):
                        excluded[s] += columns[t]
        total = contacts.scalar(self._graph, rows, columns, included, right, self._plus, excluded)
        if untouched:
            # Each untouched cell has been proved by reverse progress or
            # a free identity. Identities were already included above.
            for t, cursor in self._right.items():
                for s in cursor.reached:
                    if s in untouched and (self._plus or s != t):
                        total = contacts.credit(total, rows[s], columns[t])
        return total

    def count(self, rows, columns):
        if isinstance(self._result, ContactResult):
            early = (self._certificate(rows, columns) if self._graph.known
                     else contacts.scalar(self._graph, rows, columns, set(), {}, self._plus))
            if early is not None:
                self._result.certified = self._result.explicit == 0
                self._result.bulk = len(rows) * len(columns) - self._result.explicit
                return early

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
                    total = contacts.credit(total, weight, mass)
                    self._result.runs += 1
                    self._result.bulk += size
                else:
                    for index in range(first, first + size):
                        t = ordered[index]
                        if self._decide(s, t):
                            total = contacts.credit(total, weight, columns[t])
                        self._result.explicit += 1
        return total


def evaluate(graph, sources, targets, *, model="first", policy="reserve",
             plus=True, inverse=False, transpose=False, budget=None):
    """No partial scalar survives either overflow or event-budget exhaustion."""
    if model not in ("first", "meeting", "direct") or policy not in (
            "plain", "matched", "reserve", "unreserved", "contact", "live", "groups"):
        raise ValueError("unknown proof model or scheduling policy")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("invalid event budget")
    rows, columns = _factor(sources), _factor(targets)
    if transpose:
        rows, columns, inverse = columns, rows, not inverse
    result = {"contact": ContactResult, "live": LiveResult, "groups": GroupedResult}.get(policy, Result)()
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
