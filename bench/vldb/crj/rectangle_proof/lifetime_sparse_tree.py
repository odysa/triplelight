"""Online peak lower bounds on a fixed degree-three bipartite tree."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_sparse import Demand, Profile, run
from .lifetime_sparse_chains import solve
from .lifetime_sparse_forest import Plan


class Tree:
    """Heap vertices 1..2L-1. Even tokens are rows, odd tokens are columns."""
    def __init__(self, height):
        self.h = height
        self.size = L = 1 << height
        positions = {}
        for side in (0, 1):
            # Negative keys are the leaf publication helpers.
            keys = [-v for v in range(L, 2*L) if v % 2 != side]
            keys.extend(v for v in range(2*L-1, 1, -1) if v % 2 == side)
            positions.update((v, i) for i, v in enumerate(keys))

        self.at = {}
        for v in range(2, 2*L):
            partner = -v if v >= L else self.carrier(v)
            pair = (positions[v], positions[partner])
            self.at[v] = pair[::-1] if v % 2 else pair
        # The merge of two children has a negative event label.
        for v in range(1, L):
            self.at[-v] = positions[2*v], positions[2*v+1]
        self.events = {p: e for e, p in self.at.items()}
        side = 3*L//2-1
        self.support = Demand(side, side, sorted(self.events))
        if len(self.events) != 3*L-3:
            raise ArithmeticError("cell collision")
        self._validate(positions)
        self.plan = Plan(self.support)

    @staticmethod
    def carrier(v):
        return 2*v+1-v % 2

    def charge(self, event, winner):
        if event == -1:
            return 0, 0
        token = event if event > 0 else self.carrier(-event)
        unit = int((token == winner[token//2]) == (event > 0))
        return (0, unit) if token % 2 else (unit, 0)

    def _validate(self, positions):
        for v in range(2, 2*self.size):
            k, axis = v % 2, positions[v]
            phases = [v, -(v//2)]
            if v >= 4 and self.carrier(v//2) == v:
                phases.append(v//2)
            expect = [self.at[t][1-k] for t in phases]
            actual = (self.support.rows, self.support.cols)[k][axis]
            if expect != actual:
                raise ArithmeticError(("partner order", v, expect, actual))
        if sum(map(len, self.support.rows)) != len(positions)-1:
            raise ArithmeticError("edge count")

    def oracle(self, winner):
        steps = {p: self.charge(e, winner) for p, e in self.events.items()}
        axis = len(self.support.rows)
        p = Profile(self.support, steps, ((0,)*axis, (0,)*axis))
        if any(x > 1 for side in p.fees for x in side):
            raise ArithmeticError("nonbinary fee")
        return p

    def comparator(self, winner):
        def visit(v):
            if v < self.size:
                child = winner[v]
                yield from visit(child ^ 1)
                yield from visit(child)
                yield self.at[-v]
            if v != 1:
                yield self.at[v]
        return visit(1)

    def linear(self):
        """All linear extensions on height two via recursive available-cell sets."""
        rows, cols = self.support.rows, self.support.cols

        def search(a, b, prefix):
            if len(prefix) == len(self.events):
                yield prefix
                return
            for i, r in enumerate(a):
                if r == len(rows[i]):
                    continue
                j = rows[i][r]
                s = b[j]
                if cols[j][s] == i:
                    yield from search(a[:i]+[r+1]+a[i+1:], b[:j]+[s+1]+b[j+1:],
                                      prefix+[(i, j)])

        return search([0]*len(rows), [0]*len(cols), [])


class Play:
    """Observe the next cell, then either expose fixed data or fix the winner."""
    def __init__(self, tree, fixed=None):
        self.tree = tree
        self.fixed = fixed
        self.first, self.seen = {}, set()
        self.charges = {}
        self.max = self.live = self.pre = 0
        self.leaves = tree.size
        self.h = ([0]*len(tree.support.rows), [0]*len(tree.support.cols))
        self.held = ([0]*len(tree.support.rows), [0]*len(tree.support.cols))

    def pay(self, i, j):
        e = self.tree.events[i, j]
        if e in self.seen:
            raise ArithmeticError("repeated cell")
        self.seen.add(e)
        if e > 0:
            self.first.setdefault(e//2, e)
            if e >= self.tree.size:
                self.leaves -= 1
                if not self.leaves:
                    self.pre = self.live
        values = self.tree.charge(e, self.first if self.fixed is None else self.fixed)
        self.charges[i, j] = values
        self.live += sum(values)
        self.max = max(self.max, self.live)
        refunds = [0, 0]
        d = self.tree.support
        for t, (x, y, line) in enumerate(((i, j, d.rows[i]), (j, i, d.cols[j]))):
            if line[self.h[t][x]] != y:
                raise ArithmeticError("order violation")
            self.h[t][x] += 1
            self.held[t][x] += values[t]
            if y == line[-1]:
                refunds[t] = self.held[t][x]
                self.live -= refunds[t]
        return (*values, 0, 0, *refunds)

    def finish(self):
        if self.live or len(self.seen) != len(self.tree.events):
            raise ArithmeticError("incomplete")

    def sequence(self, cells):
        for i, j in cells:
            self.pay(i, j)
        self.finish()
        return self


def _random_order(play):
    # Available cells, with choices affected by the already revealed costs.
    tree = play.tree
    rng = Random(783)
    waiting = [tree.at[v] for v in range(tree.size, 2*tree.size)]
    while waiting:
        k = (play.max+play.live+rng.randrange(len(waiting))) % len(waiting)
        waiting[k], waiting[-1] = waiting[-1], waiting[k]
        p = waiting.pop()
        e = tree.events[p]
        play.pay(*p)
        if e > 0 and (e ^ 1) in play.seen:
            waiting.append(tree.at[-(e//2)])
        elif e < -1:
            waiting.append(tree.at[-e])
    play.finish()


def _policy(tree, mode, fixed=None):
    p = Play(tree, fixed)
    if mode == "random":
        _random_order(p)
    elif mode == "rows":
        p.sequence(tree.support.positions())
    elif mode == "centroid":
        p.sequence(tree.plan.cells)
    else:
        s = run(tree.support, p.pay, int(mode == "column_tie"), clip=mode == "clip")
        p.finish()
        if s["actual"] != p.max:
            raise ArithmeticError("accounting mismatch")
    return p


def _offline(tree, winner, *, exact=False):
    path = Play(tree, winner).sequence(tree.comparator(winner))
    if path.max != min(tree.h, 2):
        raise ArithmeticError("comparator")
    p = tree.oracle(winner)
    if solve(p) != path.max:
        raise ArithmeticError("nonforking optimum")
    if exact and p.oracle() != path.max:
        raise ArithmeticError("all-ideals comparison")
    return path.max


def _simple():
    t = Tree(2)
    modes = Counter()
    for cells in t.linear():
        a = Play(t).sequence(cells)
        if a.pre < t.h or a.charges != t.oracle(a.first).steps:
            raise ArithmeticError("height two")
        modes[a.max] += 1
    return dict(modes)


POLICIES = ("rows", "random", "row_tie", "column_tie", "clip", "centroid")


def _targeted(h):
    t = Tree(h)
    rows = {}
    for mode in POLICIES:
        a = _policy(t, mode)
        frozen = _policy(t, mode, a.first)
        optimum = _offline(t, a.first)
        profile = t.oracle(a.first)
        if (a.pre < h or a.charges != profile.steps or a.max != frozen.max
                or list(frozen.charges) != list(a.charges)):
            raise ArithmeticError(("commitment", h, mode))
        alternate = t.plan.price(profile)
        if mode == "centroid" and alternate["peak"] != a.max:
            raise ArithmeticError("centroid peak mismatch")
        rows[mode] = dict(peak=a.max, before_last=a.pre, optimum=optimum, centroid=alternate)
    return dict(vertices=len(t.support.rows)+len(t.support.cols),
                edges=len(t.events), degree=max(map(len, t.support.rows+t.support.cols)),
                centroid=t.plan.stats,
                policies=rows)


def _bad_height(play):
    largest = 0
    runs = Counter()
    for node in range(play.tree.size-1, 0, -1):
        if play.fixed[node] == play.first[node]:
            runs[node] = 1+min(runs[node*2], runs[node*2+1])
        largest = max(largest, runs[node])
    return largest


def _oblivious(height):
    tree = Tree(height)
    stats = {k: Counter() for k in POLICIES}
    vectors = {k: set() for k in POLICIES}
    for bits in product((0, 1), repeat=tree.size-1):
        owner = {i: 2*i+v for i, v in enumerate(bits, 1)}
        optimum = _offline(tree, owner, exact=True)
        for mode in POLICIES:
            play = _policy(tree, mode, owner)
            indicator = tuple(play.first[x] == owner[x] for x in owner)
            if play.max < max(optimum, _bad_height(play)) or indicator in vectors[mode]:
                raise ArithmeticError(("uniform signs", mode, indicator))
            stats[mode][play.max] += 1
            vectors[mode].add(indicator)
    return stats


if __name__ == "__main__":
    print(json.dumps(dict(height_two_orders=_simple(),
                          deterministic={h: _targeted(h) for h in (1, 2, 3, 4, 7, 10, 14)},
                          all_signs={h: _oblivious(h) for h in (1, 2, 3)}),
                     sort_keys=True, indent=2))
