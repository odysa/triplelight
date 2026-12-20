"""Exact offline work at the deadlines of one fixed eager schedule."""
from collections import deque
from dataclasses import dataclass

from ..oracle.cut import Allocation, Certificate, PrefixCut


@dataclass(frozen=True)
class Deadline:
    source: int
    target: int
    test: Certificate
    x: int
    y: int
    rounds: int


@dataclass(frozen=True)
class Terminal:
    plan: Allocation
    optional_f: int
    optional_r: int
    matching: int


def _cover(edges):
    """Return a minimum bipartite cover via alternating paths and its matching witness."""
    adj = {}
    for s, t in edges:
        adj.setdefault(s, []).append(t)
    left, right = {}, {}

    def search(roots):
        queue = deque(roots)
        seen = set(queue)
        prev = {}
        while queue:
            s = queue.popleft()
            for t in adj[s]:
                if t in prev:
                    continue
                prev[t] = s
                if t not in right:
                    return t, seen, prev
                if right[t] not in seen:
                    seen.add(right[t])
                    queue.append(right[t])
        return None, seen, prev

    for root in adj:
        t, _, prev = search([root])
        while t is not None:
            s = prev[t]
            old = left.get(s)
            left[s], right[t] = t, s
            t = old

    free, seen, prev = search(adj.keys() - left.keys())
    a, b = adj.keys() - seen, set(prev)
    if (free is not None or len(a) + len(b) != len(left)
            or any(right[t] != s or (s, t) not in edges for s, t in left.items())
            or any(s not in a and t not in b for s, t in edges)):
        raise ArithmeticError("invalid matching or vertex cover")
    return a, b


class Schedule:
    """Ordered triples (source, target, certificate) may repeat. Roles are distinct."""

    def __init__(self, demands):
        f, r = {}, {}
        self.deadlines = []
        for s, t, test in demands:
            x, y = f.get(s, 0), r.get(t, 0)
            steps = min(max(0, i - x, j - y) for i, j in test.points)
            f[s], r[t] = x + steps, y + steps
            self.deadlines.append(Deadline(s, t, test, f[s], r[t], steps))
        self.eager = Allocation(f, r)

    def check(self, plan):
        """Pay each retained event when it accrues, checking that deadline's actual caps."""
        for d in self.deadlines:
            x, y = plan.forward[d.source], plan.reverse[d.target]
            if not d.test.decided(min(d.x, x), min(d.y, y)):
                raise ArithmeticError("a deadline borrowed from the future")
        return plan

    def terminal(self):
        """Only the last event of each role may be omitted. Use no flow solver here."""
        f = {s: max(0, z - 1) for s, z in self.eager.forward.items()}
        r = {t: max(0, z - 1) for t, z in self.eager.reverse.items()}
        forced_f, forced_r, choices = set(), set(), set()
        for d in self.deadlines:
            s, t, decided = d.source, d.target, d.test.decided
            x, y = min(f[s], d.x), min(r[t], d.y)
            if decided(x, y):
                continue
            forward, reverse = decided(d.x, y), decided(x, d.y)
            if not reverse:
                forced_f.add(s)
            if not forward:
                forced_r.add(t)
            if forward and reverse:
                choices.add((s, t))

        selected_f, selected_r = _cover({(s, t) for s, t in choices
                                         if s not in forced_f and t not in forced_r})
        for s in forced_f | selected_f:
            f[s] += 1
        for t in forced_r | selected_r:
            r[t] += 1
        return Terminal(
            self.check(Allocation(f, r)),
            sum(z > 0 for z in self.eager.forward.values()) - len(forced_f),
            sum(z > 0 for z in self.eager.reverse.values()) - len(forced_r),
            len(selected_f) + len(selected_r),
        )

    def clipped(self, lag=None):
        """Optimize final prefixes with eager caps at each deadline and optional lag limit."""
        if lag is not None and (type(lag) is not int or lag < 0):
            raise ValueError("lag must be a nonnegative integer")

        def floors(lengths):
            return {v: max(0, z - lag) if lag is not None else 0 for v, z in lengths.items()}

        floor_f = floors(self.eager.forward)
        floor_r = floors(self.eager.reverse)
        f = {s: {i} if i else set() for s, i in floor_f.items()}
        r = {t: {j} if j else set() for t, j in floor_r.items()}
        clauses = []
        for d in self.deadlines:
            for i, j in d.test.clauses():
                if i <= d.x:
                    f[d.source].add(i)
                if j <= d.y:
                    r[d.target].add(j)
                clauses.append((d, i, j))

        net = PrefixCut(f, r)
        for s, i in floor_f.items():
            if i:
                net.imply(net.forward[s][i], net.sink)
        for t, j in floor_r.items():
            if j:
                net.imply(net.source, net.reverse[t][j])
        for d, i, j in clauses:
            # A literal outside this deadline is false even if a later one can afford it.
            a = net.forward[d.source][i] if i <= d.x else net.source
            b = net.reverse[d.target][j] if j <= d.y else net.sink
            net.imply(a, b)
        return self.check(net.solve())

    def replay(self, *, first_reverse=False, advice=None):
        """Pay forward debts first. With hindsight open reverse unless its event is omitted."""
        f, r, vf, vr = {}, {}, {}, {}
        for d in self.deadlines:
            s, t, decided = d.source, d.target, d.test.decided
            x, y = f.get(s, 0), r.get(t, 0)
            i, j = vf.get(s, 0), vr.get(t, 0)
            if not decided(x, y) and x < i:
                x += 1
            if not decided(x, y) and y < j:
                y += 1
            reverse = first_reverse if advice is None else d.y <= advice.reverse[t]
            while not decided(x, y):
                if (x, y) != (i, j):
                    raise ArithmeticError("uncleared debt")
                i, j = i + 1, j + 1
                if reverse:
                    y += 1
                    x += int(not decided(x, y))
                else:
                    x += 1
                    y += int(not decided(x, y))
            if (i, j) != (d.x, d.y):
                raise ArithmeticError("changed eager progress")
            f[s], r[t], vf[s], vr[t] = x, y, i, j
        return self.check(Allocation(f, r))
