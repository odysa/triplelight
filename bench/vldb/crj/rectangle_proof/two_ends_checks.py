"""Independent full-obligation replay and exact meeting oracle for a moving cut."""
from collections import Counter
import json
from math import gcd
from random import Random

from .center_cases import lower, matrix, upper
from .debt_checks import _Trace
from .expanding_checks import _Observer
from .two_ends import MAX, solve
from .two_ends_shapes import hubs, mixed
from .walks import Snapshot


ARMS = {
    "bare": (0, "links", False),
    "one": (1, "links", False),
    "two": (2, "links", False),
    "word": (2, "packed", False),
    "suffix": (0, "links", True),
    "both": (2, "links", True),
    "six": (6, "packed", True),
    "light": (0, "links", False),
    "cross": (2, "links", False),
    "all": (2, "links", True),
    "packed": (6, "packed", True),
}


def options(name):
    width, layout, suffix = ARMS[name]
    return dict(width=width, layout=layout, suffix=suffix,
                compressed=name in ("light", "cross", "all", "packed"))


def _dense(data, trace, guard):
    graph, left, right = data
    p, q = guard
    n, m = len(left), len(right)
    roles = [graph.route(side, key) for side, values in enumerate((left, right)) for key in values]
    cursor, log = [0]*len(roles), []

    def step(i, j):
        for v in (i, n+j):
            route = roles[v]
            _, value = route.events[cursor[v]]
            cursor[v] += 1
            log.append((int(v >= n), route.root, value, route.done(cursor[v])))

    def finish(i, j):
        while not trace.rules[i, n+j].decided(cursor[i], cursor[n+j]):
            step(i, j)

    tail = min(m, n) - 1
    if tail < 0:
        return log, 0, 0, None
    for i in range(tail+1):
        step(i, i)
    finish(0, 0)
    early = common = 0
    cut = None
    for k in range(1, max(m, n)):
        if cut is None:
            common = len(log) - early
            while tail >= k and q*(early+2) <= p*common:
                if trace.rules[tail, n+tail].decided(cursor[tail], cursor[n+tail]):
                    tail -= 1
                else:
                    step(tail, tail)
                    early += 2
                    if trace.rules[tail, n+tail].decided(cursor[tail], cursor[n+tail]):
                        tail -= 1
            if tail <= k:
                cut = k
        if k < n:
            for j in range(min(k, m)):
                finish(k, j)
        if k < m:
            for i in range(min(k, n)):
                finish(i, k)
        if k < min(n, m):
            finish(k, k)
    return log, common if cut else len(log), early, cut or 1


def check(data, counters, case, losses, rates=((0, 1), (1, 4), (1, 1))):
    graph, left, right = data
    trace = _Trace(*data)
    for guard in rates:
        p, q = guard
        log, common, early, cut = _dense(data, trace, guard)
        low, high = sorted((len(log), trace.base))
        if (not trace.opt <= low <= high <= 2*trace.opt or early*q > common*p
                or high-low > min(early, low-common) or (p+q)*high > (2*p+q)*low):
            raise ArithmeticError("event comparison failed")
        counters.update(orders=1, higher=len(log) > trace.base, lower=len(log) < trace.base,
                        tight_lower=high > low and (p+q)*high == (2*p+q)*low and len(log) == low,
                        tight_upper=high > low and (p+q)*high == (2*p+q)*low and len(log) == high)
        if guard == (1, 4):
            counters.update(quarter_lower=len(log) < trace.base, quarter_higher=len(log) > trace.base)
        if len(log) > trace.base:
            losses.append(dict(case=case, guard=guard, ordinary=trace.base, new=len(log), cut=cut,
                               common=common, inserted=early, optimum=trace.opt))
        for name in ARMS:
            settings = options(name)
            observed = _Observer(graph)
            trial = solve(observed, left, right, **settings, guard=guard)
            # Transposition reverses the two strips within an epoch.
            # These strips are disjoint, so only per-role order is fixed.
            # The observer labels the underlying graph orientation.
            mirrored = _Observer(graph)
            transpose = solve(mirrored, right, left, inverse=True, **settings, guard=guard)
            if (observed.log != log or trial["count"] != trace.scalar
                    or (trial["common"], trial["early"], trial["cut"]) != (common, early, cut)
                    or trial["paid"] != len(log) or transpose["count"] != trace.scalar
                    or transpose["paid"] != len(log)
                    or not settings["compressed"] and transpose["labels"] != trial["labels"]
                    or _by_role(mirrored.log) != _by_role(log)):
                raise ArithmeticError((name, guard, trace.scalar, trial, transpose))
            counters.update(runs=2, paused=trial.get("paused", 0), warm=trial["omitted"],
                            closed=trial["closed_pairs"], suffix=trial["stripe_pairs"],
                            active_suffix=trial.get("saturated", 0), overflow=trial.get("overflow", 0))
            if settings["compressed"]:
                by_role = _by_role(log)
                sides = [Counter() for _ in range(2)]
                for (d, _), entries in by_role.items():
                    sides[d].update({v for v, _ in entries if v is not None})
                f, r = sides
                repeated = {v for v in f if min(f[v], r[v]) >= 2}
                if bool(trial.get("overflow")) != (len(repeated) > settings["width"]):
                    raise ArithmeticError("inconsistent width limit")
                if not trial.get("overflow") and set(trial["labels"]) != repeated:
                    raise ArithmeticError("missed repeated label")
                missed = sum(f[v]*r[v] for v in repeated.difference(trial["labels"]))
                if trial["calls"] > min(len(left), len(right)) + 5*len(log)//2 + missed:
                    raise ArithmeticError("unexpected call count")


def _by_role(log):
    roles = {}
    for side, key, value, done in log:
        roles.setdefault((side, key), []).append((value, done))
    return roles


def tiny():
    stats, losses = Counter(), []
    for mask in range(512):
        graph = matrix(3, mask)
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            check((graph, {1: 7, 2: 2, 3: 1}, right), stats, [mask, len(right)], losses)
    return dict(stats=stats, losses=losses)


def random_shapes():
    rng = Random(15083)
    stats, losses = Counter(), []
    for i in range(512):
        n = rng.randrange(4, 17)
        nodes = range(n)
        count = rng.randrange(min(n*n, 4*n)+1)
        graph = Snapshot(nodes, (divmod(e, n) for e in rng.sample(range(n*n), count)))

        def bag():
            return {v: rng.randrange(1, 10) for v in sorted(rng.sample(nodes, rng.randrange(1, n+1)))}

        check((graph, bag(), bag()), stats, i, losses, rates=((1, 4), (2, 3)))
    return dict(seed=15083, stats=stats, losses=losses)


def endpoints():
    out = []
    for b in range(2, 13):
        for a in range(1, b):
            if gcd(a, b) != 1:
                continue
            k = 4*a
            common, extra = 4*k*b//a, 4*k
            for tag, data in (("loss", upper(2*k*(b-a)//a, k-2)), ("win", lower(2*k*b//a-2, k+1))):
                base = solve(*data, guard=(0, 1))
                new = solve(*data, guard=(a, b), suffix=True)
                smaller, larger = common + extra, common + 2*extra
                expected = (smaller, larger) if tag == "loss" else (larger, smaller)
                if ((base["paid"], new["paid"]) != expected
                        or (new["common"], new["early"]) != (common, extra)
                        or new["count"] != (3 if tag == "loss" else (k+1)**2)):
                    raise ArithmeticError((a, b, tag, base, new))
                out.append(dict(guard=[a, b], case=tag, old=base["paid"], new=new["paid"]))
    return out


def limits():
    totals = Counter()
    for data in (mixed(7, dense=False), mixed(7, dense=True), hubs(11, 2)):
        graph, left, right = data
        ref = _Trace(*data)
        log, _, _, _ = _dense(data, ref, (1, 4))
        for name in ARMS:
            for cap in range(len(log)+1):
                observed = _Observer(graph)
                trial = solve(observed, left, right, **options(name), cap=cap)
                if (observed.log != log[:2*(cap//2)]
                        or trial["count"] != (ref.scalar if cap == len(log) else None)):
                    raise ArithmeticError("invalid cap outcome")
                totals.update(refusals=trial["count"] is None, complete=trial["count"] is not None)
    graph, left, right = hubs(7, 2)
    if solve(graph, {}, right)["count"] or solve(graph, left, {})["count"]:
        raise ArithmeticError("empty factor result")
    for invalid in ({2: 0}, {3: 1, 2: 1}, {2: MAX+1}, {1: True}):
        try:
            solve(graph, invalid, right)
        except ValueError:
            totals["invalid"] += 1
            continue
        raise ArithmeticError("invalid factor accepted")
    try:
        solve(graph, {min(left): MAX}, right)
    except OverflowError:
        totals["overflow"] += 1
        return totals
    raise ArithmeticError("COUNT range not enforced")


if __name__ == "__main__":
    print(json.dumps(dict(limits=limits(), examples=endpoints(), exhaustive=tiny(),
                          random=random_shapes()), sort_keys=True, indent=2))
