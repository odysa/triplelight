"""Sorted-posting deferral on independent deterministic graph traces for nonempty paths."""
from collections import deque
from dataclasses import dataclass

from ..oracle.cut import Allocation, Certificate
from .oracles import Schedule


class _Tape:
    """One positive-length BFS, with one end event per posting, including the empty list."""

    def __init__(self, adj, root):
        waiting = deque([root])
        self.labels = [frozenset()]
        self.events = []
        self.first = {}
        self.degree = len(adj[root])
        while waiting:
            u = waiting.popleft()
            for v in sorted(adj[u]):
                self.events.append(v)
                if v not in self.first:
                    self.first[v] = len(self.events)
                    if v != root:
                        waiting.append(v)
                self.labels.append(self.labels[-1] | {v})
            self.events.append(None)
            self.labels.append(self.labels[-1])

    def excludes(self, paid, logical, source, seen, meet):
        """Every unpaid event must be a later neighbor in the initial posting."""
        if not 0 < paid < logical <= self.degree:
            return False
        last = self.events[paid - 1]
        return source <= last and (not meet or all(v <= last for v in seen))


@dataclass
class Replay:
    plan: Allocation
    max_lag: int
    exclusions: int
    history: list


class Graph:
    """Use transitive closure for answers and first-occurrence ranks for the eager schedule."""

    def __init__(self, vertices, edges):
        f, r = {u: set() for u in vertices}, {u: set() for u in vertices}
        for s, t in edges:
            f[s].add(t)
            r[t].add(s)
        self.f = {v: _Tape(f, v) for v in f}
        self.r = {v: _Tape(r, v) for v in r}
        self.reach = {s: set(neighbors) for s, neighbors in f.items()}
        for pivot in f:
            for targets in self.reach.values():
                if pivot in targets:
                    targets.update(self.reach[pivot])
        self.tests = {}
        for s, left in self.f.items():
            for t, right in self.r.items():
                x = left.first.get(t, len(left.events))
                y = right.first.get(s, len(right.events))
                matches = [(left.first[v], right.first[v]) for v in left.first.keys() & right.first.keys()]
                self.tests[s, t, False] = Certificate.witnesses(x, y)
                self.tests[s, t, True] = Certificate.witnesses(x, y, matches)

    def schedule(self, requests, meet):
        return Schedule((s, t, self.tests[s, t, meet]) for s, t in requests)

    def _answer(self, s, t, x, y, meet):
        left, right = self.f[s], self.r[t]
        a, b = left.labels[x], right.labels[y]
        if t in a or s in b or (meet and not a.isdisjoint(b)):
            return True
        if x == len(left.events) or y == len(right.events):
            return False
        return None

    def forward(self, schedule, meet, fence):
        """An explicit replay. Read hidden entries only in independent assertions."""
        f, r, logical = {}, {}, {}
        history = []
        exclusions = max_lag = 0
        for d in schedule.deadlines:
            s, t = d.source, d.target
            x, y, cap = f.get(s, 0), r.get(t, 0), logical.get(t, 0)
            while (answer := self._answer(s, t, x, y, meet)) is None:
                if y < cap:
                    if not fence or not self.r[t].excludes(y, cap, s, self.f[s].labels[x], meet):
                        y += 1
                        continue
                    exclusions += 1
                    if self._answer(s, t, x, cap, meet) is not None:
                        raise ArithmeticError("bad exclusion at logical progress")
                x += 1
                cap += 1
            if (x, cap) != (d.x, d.y) or answer != (t in self.reach[s]):
                raise ArithmeticError("changed eager progress or reachability")
            if not 0 <= y <= cap or (not fence and cap - y > 1):
                raise ArithmeticError("illegal lag")
            f[s], r[t], logical[t] = x, y, cap
            history.append(y)
            max_lag = max(max_lag, cap - y)
        return Replay(schedule.check(Allocation(f, r)), max_lag, exclusions, history)

    def compare(self, requests, meet=True):
        schedule = self.schedule(requests, meet)
        plain = self.forward(schedule, meet, False)
        multi = self.forward(schedule, meet, True)
        if plain.plan != schedule.replay() or multi.plan.forward != plain.plan.forward:
            raise ArithmeticError("changed opening or forward progress")
        if any(y > p for y, p in zip(multi.history, plain.history)):
            raise ArithmeticError("exceeded one-bit reverse work")
        return schedule, plain, multi

    def fresh(self, requests, meet, choices):
        """Replay an alternative policy with an independent opening bit for each demand."""
        f, r, owed_f, owed_r = {}, {}, set(), set()
        for (s, t), reverse in zip(requests, choices, strict=True):
            x, y = f.get(s, 0), r.get(t, 0)
            if s in owed_f and self._answer(s, t, x, y, meet) is None:
                x += 1
                owed_f.remove(s)
            if t in owed_r and self._answer(s, t, x, y, meet) is None:
                y += 1
                owed_r.remove(t)
            while self._answer(s, t, x, y, meet) is None:
                if reverse:
                    y += 1
                    if self._answer(s, t, x, y, meet) is not None:
                        owed_f.add(s)
                        break
                    x += 1
                else:
                    x += 1
                    if self._answer(s, t, x, y, meet) is not None:
                        owed_r.add(t)
                        break
                    y += 1
            if self._answer(s, t, x, y, meet) != (t in self.reach[s]):
                raise ArithmeticError("incorrect verdict")
            f[s], r[t] = x, y
        return Allocation(f, r).cost
