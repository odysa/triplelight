"""Replay both strips with every cell present and independent full BFS tapes."""
from collections import Counter
from dataclasses import asdict
from itertools import product
import json
from math import gcd
import random

from ..oracle.cut import minimum
from .center import MAX, solve as center
from .center_cases import lower, matrix, trap, upper
from .expanding import solve
from .layer_checks import verify
from .rectangle_checks import _staircase
from .walks import Snapshot
from .window_units import chains


class _Observer:
    def __init__(self, graph):
        self.graph = graph
        self.known = graph.known
        self.log = []

    def stream(self, side, root):
        for v, done in self.graph.stream(side, root):
            self.log.append((side, root, v, done))
            yield v, done


def _dense(graph, left, right, guard):
    """Pay every ordered obligation, even if already known or exhausted."""
    a, b = guard
    n, m = len(left), len(right)
    q = min(n, m)
    forward = [graph.route(0, s) for s in left]
    reverse = [graph.route(1, t) for t in right]
    rows, cols = [0] * n, [0] * m
    paid, trial = [], 0

    def meets(i, j):
        f, r = forward[i], reverse[j]
        return (f.reaches(r.root, rows[i]) or r.reaches(f.root, cols[j])
                or any(u <= rows[i] and r.reaches(x, cols[j]) for x, u in f.arrival.items()))

    def step(i, j):
        for side, v, axis, cursor in ((0, i, forward, rows), (1, j, reverse, cols)):
            route = axis[v]
            _, term = route.events[cursor[v]]
            cursor[v] += 1
            paid.append((side, route.root, term, route.done(cursor[v])))

    def finish(i, j, limit=None):
        while not meets(i, j) and not forward[i].done(rows[i]) and not reverse[j].done(cols[j]):
            if len(paid) == limit:
                return
            step(i, j)

    if not q:
        return paid, None, trial
    for d in range(q):
        step(d, d)
    finish(0, 0)
    seed = len(paid) - 2 * q
    h = forward[0].events[rows[0] - 1][1]
    if h != reverse[0].events[cols[0] - 1][1]:
        h = None

    def hot(i):
        return forward[i].reaches(h, rows[i]) and reverse[i].reaches(h, cols[i])

    switch = None
    for k in range(1, max(m, n)):
        if h is not None and switch is None:
            estimate = 0
            for i in range(k, q):
                if not hot(i):
                    if meets(i, i) or forward[i].done(rows[i]) or reverse[i].done(cols[i]):
                        break
                    estimate += seed
            if estimate and estimate * b <= a * len(paid):
                switch = k
                before = len(paid)
                for i in range(k, q):
                    finish(i, i, len(paid) + seed)
                    if not hot(i):
                        break
                trial = len(paid) - before
        if k < n:
            for j in range(min(k, m)):
                finish(k, j)
        if k < m:
            for i in range(min(k, n)):
                finish(i, k)
        if k < q:
            finish(k, k)
    return paid, switch, trial


def _case(graph, left, right, totals, rates=((0, 1), (1, 4), (1, 1))):
    closure = graph.closure(left, True, False)
    expected = sum(left[s] * right[t] for s, t in product(left, right) if t in closure[s])
    fronts = {(s, t): _staircase(graph, set(), s, t, True, False, "meeting")
              for s, t in product(left, right)}
    price = minimum(fronts).cost
    baseline = center(graph, left, right, policy="probe").paid
    for rate in rates:
        p, q = rate
        observer = _Observer(graph)
        run = solve(observer, left, right, guard=rate)
        reverse = solve(graph, right, left, guard=rate, inverse=True)
        dense, start, trial = _dense(graph, left, right, rate)
        verify(run.price, price)
        low, high = sorted((baseline, run.paid))
        if (run != reverse or run.count != expected or run.switch != start or run.early != trial
                or observer.log != dense or run.paid != len(dense)
                or not price <= run.paid <= 2 * price or run.early > run.planned
                or run.planned * q > p * run.common or high - low > min(trial, low - run.common)
                or high * (p + q) > low * (2 * p + q)):
            raise ArithmeticError((rate, run, expected, price, baseline))
        totals.update(controls=1, decisions=run.calls, expanded=run.omitted,
                      closed=run.closed_pairs, switches=start is not None,
                      events=len(dense), releases=run.released,
                      improved=run.paid < baseline, regressed=run.paid > baseline,
                      deferred=run.deferred, optimal=run.paid == price)


def exhaustive():
    checks = Counter()
    for mask in range(512):
        graph = matrix(3, mask)
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            _case(graph, {1: 7, 2: 2, 3: 1}, right, checks)
    return dict(graphs=512, forward=checks, transposes=checks["controls"])


def sampled():
    checks = Counter()
    rng = random.Random(10685)
    for _ in range(512):
        n = rng.randrange(4, 21)
        vertices = range(n)
        edges = rng.sample(list(product(vertices, repeat=2)), rng.randrange(min(n*n+1, 5*n)))
        graph = Snapshot(vertices, edges)

        def bag():
            return {v: rng.randrange(1, 9) for v in sorted(rng.sample(vertices, rng.randrange(1, n+1)))}

        _case(graph, bag(), bag(), checks, ((1, 4), (1, 1)))
    return dict(seed=10685, graphs=512, forward=checks, transposes=checks["controls"])


def endpoints():
    cases = []
    for b in range(2, 13):
        for a in range(1, b):
            if gcd(a, b) > 1:
                continue
            k = 4 * a
            common, extra = 4 * k * b // a, 4 * k
            expected = common + extra, common + 2 * extra
            for which, shape, count in (
                ("upper", upper(2 * k * (b-a) // a, k-2), 3),
                ("lower", lower(2 * k * b // a - 2, k+1), (k+1)**2),
            ):
                base = center(*shape, policy="probe")
                run = solve(*shape, guard=(a, b))
                if ((base.paid, run.paid) != expected or run.early != extra or run.common != common
                        or run.count != count or base.count != count):
                    raise ArithmeticError((a, b, which, base, run))
                cases.append(dict(case=which, guard=[a, b], common=common, trial=extra,
                                  probe=base.paid, new=run.paid))
                expected = expected[::-1]
    return cases


def boundaries():
    g, (a, b) = chains(7, 2, False)
    left, right = dict.fromkeys(a, 1), dict.fromkeys(b, 1)
    paid, _, _ = _dense(g, left, right, (1, 4))
    for cap in range(len(paid) + 1):
        observer = _Observer(g)
        run = solve(observer, left, right, cap=cap)
        if (run.count is None) != (cap < len(paid)) or observer.log != paid[:(cap//2)*2]:
            raise ArithmeticError("incorrect refusal boundary")
        verify(run.price, 70)
    for bad in ({1: 0}, {2: MAX+1}, {3: 1, 1: 1}, {2: True}):
        try:
            solve(g, bad, right)
        except ValueError:
            continue
        raise ArithmeticError("invalid factor")
    if solve(g, {}, right).count or solve(g, {min(left): MAX}, {min(right): 1}).count != MAX:
        raise ArithmeticError("boundary result")
    try:
        solve(g, {min(left): MAX}, {min(right): 2})
    except OverflowError:
        return dict(refused=len(paid), invalid=4, overflow=1)
    raise ArithmeticError("missing overflow")


def traps():
    runs = []
    checks = Counter()
    for n, collision in product((3, 9, 64, 256), (False, True)):
        data = trap(n, collision)
        _case(*data, checks)
        runs.append(dict(depth=n, collision=collision, result=asdict(solve(*data))))
    return dict(checks=checks, trials=runs)


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=exhaustive(), sample=sampled(), cases=endpoints(),
                          limits=boundaries(), traps=traps()), indent=2, sort_keys=True))
