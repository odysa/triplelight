"""Exact implicit optimum when one event at each endpoint resolves every pair."""
from collections import Counter, deque
from dataclasses import dataclass

from ..oracle.cut import _Flow
from . import contacts
from .reserve import _factor, matching


@dataclass(frozen=True)
class Contact:
    optimum: int
    lower: int
    count: int
    roles: int
    events_read: int
    vertices: int
    arcs: int
    full_choices: int


class _Shore:
    def __init__(self, graph, keys, opposite, plus, direction):
        self.direction = direction
        self.first = {
            v: graph.first(direction, v) for v in keys
            if graph.known and len(opposite) > (not plus and v in opposite)
        }
        self.live = {v: w for v, w in self.first.items() if w is not None}
        self.freq = Counter(self.live.values())

    def required(self, opposite, plus):
        """An omitted positive root forces a later direct arrival in its partner."""
        return {v for v in self.live
                if len(opposite.live) - opposite.freq[v] >
                (not plus and v in opposite.live and opposite.live[v] != v)}

    def levels(self, graph, opposite, plus):
        """The only useful long level is exhaustion, only below the degree cutoff."""
        full = {}
        work = len(self.first)
        for v in self.live:
            degree = len(opposite.first) - (not plus and v in opposite.first)
            positives = len(opposite.live) - (not plus and v in opposite.live)
            # Full traversal contains these distinct target discoveries and
            # at least one list end at each such target and at the seed.
            minimum = 2 * positives + int(not plus or v not in opposite.live)
            if degree == positives or minimum > degree:
                continue
            size = graph.exhaustion(self.direction, v, degree)
            work += (degree if size is None else size) - 1
            if size is not None:
                full[v] = size
        return full, work


@dataclass
class _Savings:
    one: dict
    gain: int
    extra_read: int


def _discount(graph, side, opposite, plus):
    """Savings when every root here is present and some opposite roots are omitted."""
    n = len(opposite.first)
    if n == 0:
        return _Savings({}, 0, 0)
    total = work = 0
    single = Counter()
    pairs = Counter()
    for root, first in side.live.items():
        # Nonempty continuation costs at least two beyond the first
        # token unless that token is a loop followed by an end marker.
        extension = 2
        if first == root:
            work += 1
            extension = 1 if graph.exhaustion(side.direction, root, 2) == 2 else 2
        total += extension
        possible = {first} if plus else {root, first}
        holes = [v for v in possible if v in opposite.first]
        for v in holes:
            single[v] += extension
        if len(holes) == 2:
            pairs[tuple(sorted(holes))] += extension

    one = {v: 1 - total + single[v] for v in opposite.first}
    gain = max(0, max(one.values()))
    if n >= 2:
        gain = max(gain, 2 - total + max(pairs.values(), default=0))
    if n >= 3 and total < n:
        # Every nonempty role must exhaust if at least three opposite
        # roles are omitted. Stop as soon as this cannot save work.
        left = n
        for root, first in side.live.items():
            size = graph.exhaustion(side.direction, root, left + 1)
            spent = left if size is None else size - 1
            work += spent - (first == root)
            left -= spent
            if left == 0:
                break
        gain = max(gain, left)
    return _Savings(one, gain, work)


def _formula(graph, left, right, plus):
    f = _discount(graph, left, right, plus)
    r = _discount(graph, right, left, plus)
    gain = max(f.gain, r.gain)
    if not plus:
        for root in f.one.keys() & r.one.keys():
            gain = max(gain, f.one[root] + r.one[root])
    return gain, f.extra_read + r.extra_read


def _colors(keys, exclusions):
    """Each pair of holes has the form {v, first(v)}. Peel its pseudoforest."""
    adj = {key: set() for key in keys}
    for holes in exclusions.values():
        if len(holes) == 2:
            a, b = holes
            adj[a].add(b)
            adj[b].add(a)
    pending = deque(v for v in keys if len(adj[v]) <= 2)
    stack = []
    while pending:
        v = pending.popleft()
        later = adj.pop(v)
        stack.append((v, later))
        for u in later:
            adj[u].remove(v)
            if len(adj[u]) == 2:
                pending.append(u)
    if adj:
        raise ArithmeticError("two-hole graph has minimum degree greater than two")
    color = {}
    for v, later in reversed(stack):
        taken = {color[u] for u in later}
        color[v] = next(c for c in range(3) if c not in taken)
    return color


class _Cut:
    def __init__(self, active):
        self.net = _Flow()
        self.src, self.dst = self.net.node(), self.net.node()
        self.inf = active + 1

    def _arc(self, u, v, swap):
        if swap:
            self.net.arc(v, u, self.inf)
        else:
            self.net.arc(u, v, self.inf)

    def _bill(self, size, reverse):
        token = self.net.node()
        if reverse:
            self.net.arc(token, self.dst, size)
        else:
            self.net.arc(self.src, token, size)
        return token

    def tokens(self, side, sizes, reverse):
        one, all_events = {}, {}
        for v, first in side.first.items():
            one[v] = self._bill(1, reverse)
            if first is None:
                all_events[v] = one[v]
            elif v in sizes:
                all_events[v] = self._bill(sizes[v] - 1, reverse)
                self._arc(one[v], all_events[v], reverse)
            else:
                all_events[v] = self.dst if reverse else self.src
        return one, all_events

    def _prefix(self, keys, one, reverse):
        spans = []
        for key in keys:
            if not spans:
                spans.append(one[key])
            else:
                head = self.net.node()
                self._arc(head, spans[-1], reverse)
                self._arc(head, one[key], reverse)
                spans.append(head)
        return spans

    def link(self, first, full, opposite, plus, reverse):
        exclude = {}
        for root, reached in first.items():
            holes = {reached} if plus else {root, reached}
            exclude[root] = {v for v in holes if v in opposite}
        colors = _colors(opposite, exclude)
        for c in range(3):
            order = [v for v in opposite if colors[v] == c]
            if not order:
                continue
            position = {v: i for i, v in enumerate(order)}
            prefix = self._prefix(order, opposite, reverse)
            suffix = self._prefix(reversed(order), opposite, reverse)[::-1]
            for root, key in full.items():
                cut = next((position[v] for v in exclude[root] if v in position), len(order))
                if cut:
                    self._arc(key, prefix[cut - 1], reverse)
                if cut + 1 < len(order):
                    self._arc(key, suffix[cut + 1], reverse)

    def solve(self, left, right, plus, forward, reverse):
        f, f_all = self.tokens(left, forward, False)
        r, r_all = self.tokens(right, reverse, True)
        self.link(left.first, f_all, r, plus, False)
        self.link(right.first, r_all, f, plus, True)
        for s, t in left.live.items():
            if (plus or s != t) and right.live.get(t) == s:
                self._arc(f[s], r[t], False)
        cost, _ = self.net.cut(self.src, self.dst)
        if cost >= self.inf:
            raise ArithmeticError("failed to find the known first-event solution")
        return cost, len(self.net.edges), len(self.net.to) // 2


def optimum(graph, sources, targets, *, plus=True, inverse=False, model="meeting", force_cut=False):
    """None means outside the theorem's domain. No claim of infeasibility."""
    if model not in ("first", "meeting", "direct"):
        raise ValueError("unknown proof family")
    a, b = _factor(sources), _factor(targets)
    left = _Shore(graph, a, b, plus, int(inverse))
    right = _Shore(graph, b, a, plus, int(not inverse))
    if not contacts.covered(left.live, right.live, right.freq, plus, model, a.keys() | b.keys()):
        return None
    count = contacts.scalar(graph, a, b, left.live, right.live, plus)
    roles = len(left.first) + len(right.first)
    u = left.required(right, plus)
    v = right.required(left, plus)
    free_left = [s for s in left.first if s not in u]
    free_right = [t for t in right.first if t not in v]
    lower = len(u) + len(v) + len(matching(free_left, free_right, plus))
    if not force_cut:
        if roles == len(left.live) + len(right.live):
            return Contact(lower, lower, count, roles, roles, 0, 0, 0)
        gain, extra = _formula(graph, left, right, plus)
        if not lower <= roles - gain <= roles or extra > 2 * roles:
            raise ArithmeticError("unexpected first-contact savings or excess reads")
        return Contact(roles - gain, lower, count, roles, roles + extra, 0, 0, 0)
    forward, work_f = left.levels(graph, right, plus)
    reverse, work_r = right.levels(graph, left, plus)
    cost, vertices, arcs = _Cut(roles).solve(left, right, plus, forward, reverse)
    if not lower <= cost <= roles:
        raise ArithmeticError("implicit cut escaped the first-event bounds")
    return Contact(cost, lower, count, roles, work_f + work_r, vertices, arcs,
                   len(forward) + len(reverse))
