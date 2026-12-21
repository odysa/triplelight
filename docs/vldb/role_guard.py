"""Reference replay for selected weighted endpoint IDs on complete ordered class tapes."""

from collections import Counter
from dataclasses import dataclass, field


class Axis:
    """Distinct positive IDs in input order and at most two selected per endpoint class."""

    def __init__(self, weighted, owner):
        self.owner = owner
        self.weight = {}
        self.total = Counter()
        self.selected = {}
        self.spare = {}
        for x, w in weighted:
            if type(w) is not int or w < 0:
                raise ValueError("nonnegative integer multiplicities required")
            if not w:
                continue
            self.weight[x] = self.weight.get(x, 0) + w
            role = owner[x]
            self.total[role] += w
            if self.selected.setdefault(role, [x])[0] != x:
                self.spare.setdefault(role, x)

    def extend(self, role):
        if role not in self.spare:
            return False
        self.selected[role].append(self.spare[role])
        return True

    def ids(self):
        return [x for x in self.weight if x in self.selected[self.owner[x]]]


class Selection:
    """Pay the original diagonal once and label the first selected nonidentity per cell."""

    def __init__(self, model, left, right):
        self.model = model
        self.left = a = Axis(left, model.source)
        self.right = b = Axis(right, model.target)
        self.removed = Counter()
        self.diagonal = 0
        if model.plus:
            return
        for x in a.weight.keys() & b.weight.keys():
            mass = a.weight[x] * b.weight[x]
            self.removed[model.key(x, x)] += mass
            if x in model.active:
                self.diagonal += mass
        for s, t in self.removed:
            if a.selected[s][0] == b.selected[t][0] and self.due(s, t):
                if not b.extend(t) and not a.extend(s):
                    raise ArithmeticError("positive residual requires another ID")

    def due(self, s, t):
        return self.left.total[s] * self.right.total[t] - self.removed[s, t]

    def charge(self, x, y):
        if not self.model.known or (not self.model.plus and x == y):
            return None
        s, t = self.model.key(x, y)
        for u in self.left.selected[s]:
            for v in self.right.selected[t]:
                if self.model.plus or u != v:
                    return self.due(s, t) if (x, y) == (u, v) else 0
        raise ArithmeticError("missing selected request")


@dataclass
class Cursor:
    events: list
    opposite: dict
    depth: int = 0
    first: dict = field(default_factory=dict)
    labels: set = field(default_factory=set)
    current: int | None = None
    last: int | None = None

    def advance(self):
        origin, x = self.events[self.depth]
        self.depth += 1
        if x is None:
            self.current = self.last = None
        else:
            self.first.setdefault(self.opposite[x], origin)
            self.current, self.last = origin, x
            self.labels.add(x)

    def direct(self, x):
        goal = self.opposite[x]
        return goal in self.first and (
            self.first[goal] != self.current or self.last >= x
        )

    def exhausted(self):
        return self.depth == len(self.events)


class Guard:
    """The oracle uses prepared tapes. Only advance() may read the next event."""

    def __init__(self, model, literal=True):
        self.model = model
        self.literal = literal
        self.forward, self.reverse = {}, {}
        self.rounds = 0

    def resolve(self, x, y):
        a, b = self.model.key(x, y)
        if a not in self.forward:
            self.forward[a] = Cursor(self.model.forward[a].steps, self.model.target)
        if b not in self.reverse:
            self.reverse[b] = Cursor(self.model.reverse[b].steps, self.model.source)
        f, r = self.forward[a], self.reverse[b]
        while True:
            if f.direct(y) or r.direct(x):
                return True
            if self.literal and not f.labels.isdisjoint(r.labels):
                return True
            if f.exhausted() or r.exhausted():
                return False
            f.advance()
            r.advance()
            self.rounds += 1

    def total(self, selected, retire=True):
        result = selected.diagonal
        left, right = selected.left, selected.right
        for x in left.ids():
            for y in right.ids():
                amount = selected.charge(x, y)
                if amount is not None and self.resolve(x, y):
                    result += amount
            role = left.owner[x]
            if retire and x == left.selected[role][-1]:
                self.forward.pop(role, None)
        return result
