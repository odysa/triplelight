"""Exact tiny offline prefix plans with physically purchased propagation proofs."""
from dataclasses import dataclass

from ..oracle.cut import Certificate, minimum
from ..oracle.graph import Cursor, LimitExceeded, meetings, pairs


class Trail:
    """Positive arrival, list-head and end ranks in one fixed BFS stream."""

    def __init__(self, root, relation, remaining):
        cursor = Cursor(root, relation)
        self.root = root
        self.arrivals = {}
        self.heads = {}
        self.ends = {}
        self.solo = [(0, root)]
        while not cursor.done:
            if cursor.length >= remaining:
                raise LimitExceeded("profile_events")
            vertex = cursor.pending[0]
            w = cursor.step()
            if w is not None:
                self.arrivals.setdefault(w, cursor.length)
            else:
                self.ends[vertex] = cursor.length
                if not cursor.done:
                    self.heads[cursor.pending[0]] = cursor.length
                    if len(cursor.pending) == 1:
                        self.solo.append((cursor.length, cursor.pending[0]))
        self.length = cursor.length
        self.first = next((w for w in self.arrivals if w != root), None)


@dataclass(frozen=True)
class Axis:
    root: tuple
    direct: int
    # One external threshold lowers the direct cost to a given rank.
    alternatives: tuple = ()
    # For a union, every unfinished list must have some activated provider.
    requirements: tuple = ()

    def need(self, available):
        if self.requirements:
            for rank, offers in self.requirements:
                if not any(available[k] >= y for k, y in offers):
                    return rank
            return 0
        return min((x for x, k, y in self.alternatives if available[k] >= y), default=self.direct)

    def split(self, trial, upper):
        own = trial[self.root]
        if own < self.need(upper):
            return None
        for rank, offers in self.requirements:
            if rank > own and not any(trial[k] >= y for k, y in offers):
                return next((k, y) for k, y in offers if upper[k] >= y)
        return next(((k, y) for x, k, y in self.alternatives
                     if x <= own and trial[k] < y <= upper[k]), None)


def _axis(trails, key, goal, side, guard, relay):
    profile = trails[key]
    direct = profile.arrivals.get(goal)
    if direct is not None:
        if relay == "none":
            return Axis(key, direct)
        contacts = profile.heads if relay == "head" else profile.arrivals
        if relay == "first":
            side = [(key[0], profile.first)] if profile.first is not None else []
        offers = []
        for k in side:
            rank = contacts.get(k[1])
            bridge = trails[k].arrivals.get(goal)
            if k != key and rank is not None and rank < direct and bridge is not None:
                offers.append((rank, k, bridge))
        return Axis(key, direct, alternatives=tuple(offers))
    if guard == "none":
        return Axis(key, profile.length)

    eligible = [(k, trails[k].length) for k in side if k != key and goal not in trails[k].ends]
    if guard == "union":
        requirements = []
        for v, rank in reversed(profile.ends.items()):
            offers = tuple((k, length) for k, length in eligible if v in trails[k].ends)
            requirements.append((rank, offers))
            if not offers:
                break  # This list is mandatory even under optimistic availability.
        return Axis(key, profile.length, requirements=tuple(requirements))

    alternatives = []
    for k, length in eligible:
        covered = trails[k].ends
        if guard == "sole":
            rank = next((i for i, v in profile.solo if v in covered), profile.length)
        else:
            rank = max((i for v, i in profile.ends.items() if v not in covered), default=0)
        if rank < profile.length:
            alternatives.append((rank, k, length))
    return Axis(key, profile.length, alternatives=tuple(alternatives))


def _cells(graph, rows, plus, inverse, meeting, guard, relay, events, work):
    if guard not in ("none", "sole", "one", "union") or relay not in ("none", "head", "arrival", "first"):
        raise ValueError("unknown propagation model")
    if len(rows) > work:
        raise LimitExceeded("propagation_inputs")
    active = [p for p in dict.fromkeys(pairs(rows)) if graph.free(*p, plus) is None]
    trails = {}
    sides = {}
    for i, (side, relation) in enumerate(zip("fr", graph.orient(inverse))):
        roots = [(side, v) for v in dict.fromkeys(p[i] for p in active)]
        for key in roots:
            trails[key] = Trail(key[1], relation, events)
            events -= trails[key].length
        if relay == "first":
            # One auxiliary per principal, with no recursive expansion.
            helpers = dict.fromkeys(trails[key].first for key in roots)
            for v in helpers:
                if v is not None and (side, v) not in trails:
                    trails[side, v] = Trail(v, relation, events)
                    events -= trails[side, v].length
        sides[side] = roots

    cells = {}
    for s, t in active:
        f, r = trails["f", s], trails["r", t]
        if (t in f.arrivals) != (s in r.arrivals):
            raise ArithmeticError("forward and reverse truth disagree")
        positive = t in f.arrivals
        for side, profile in (("f", f), ("r", r)):
            width = 1 if positive or guard == "none" else len(profile.ends)
            work -= width * (1 + len(sides[side]))
        if meeting:
            work -= len(f.arrivals)
        if work < 0:
            raise LimitExceeded("propagation_tests")
        left = _axis(trails, ("f", s), t, sides["f"], guard, relay)
        right = _axis(trails, ("r", t), s, sides["r"], guard, relay)
        both = tuple(meetings(f, r)) if positive and meeting else ()
        cells[s, t] = left, right, both
    return cells, {k: p.length for k, p in trails.items()}


def _cut(cells, lower, upper, available, penalty):
    def shift(key, rank):
        return max(0, rank - lower[key]) if rank <= upper[key] else penalty

    certificates = {}
    for pair, (f, r, meets) in cells.items():
        x = shift(f.root, f.need(available))
        y = shift(r.root, r.need(available))
        both = ((shift(f.root, i), shift(r.root, j)) for i, j in meets)
        certificates[pair] = Certificate.witnesses(x, y, both)
    plan = minimum(certificates)
    lengths = lower.copy()  # Includes paid helpers absent from principal axes.
    for side, allocation in (("f", plan.forward), ("r", plan.reverse)):
        for root, paid in allocation.items():
            lengths[side, root] += paid
    return lengths


def _violation(cells, trial, upper):
    for f, r, meets in cells.values():
        i, j = trial[f.root], trial[r.root]
        if i >= f.need(trial) or j >= r.need(trial) or any(i >= a and j >= b for a, b in meets):
            continue
        split = f.split(trial, upper) or r.split(trial, upper)
        if split is None:
            raise ArithmeticError("failed relaxed proof has no missing foreign activation")
        return split
    return None


@dataclass(frozen=True)
class Solution:
    cost: int
    direct: int
    relaxation: int
    branches: int
    lengths: dict


def exact(graph, rows, plus, inverse, *, meeting=False, guard="union", relay="none",
          events=500_000, work=1_000_000, states=10_000):
    """Branch only on missing foreign thresholds. No timeout returns an optimum."""
    if any(type(n) is not int or n < 0 for n in (events, work, states)):
        raise ValueError("expected nonnegative integer limits")
    cells, full = _cells(graph, rows, plus, inverse, meeting, guard, relay, events, work)
    zero = dict.fromkeys(full, 0)
    penalty = sum(full.values()) + 1
    best = _cut(cells, zero, full, zero, penalty)
    cost = direct = sum(best.values())
    stack = [(zero, full)]
    visited = 0
    while stack:
        if visited >= states:
            raise LimitExceeded("propagation_cuts")
        lo, hi = stack.pop()
        trial = _cut(cells, lo, hi, hi, penalty)
        value = sum(trial.values())
        if not visited:
            relaxation = value
        visited += 1
        if value >= cost:
            continue
        split = _violation(cells, trial, hi)
        if split is None:
            best, cost = trial, value
            continue
        key, rank = split
        if not lo[key] < rank <= hi[key]:
            raise ArithmeticError("nonshrinking activation branch")
        if (len(stack)+2)*len(full) > work:
            raise LimitExceeded("propagation_stack")
        stack.append((lo, hi | {key: rank-1}))
        stack.append((lo | {key: rank}, hi))
    if _violation(cells, best, full) or not relaxation <= cost <= direct:
        raise ArithmeticError("invalid final allocation")
    return Solution(cost, direct, relaxation, visited, best)
