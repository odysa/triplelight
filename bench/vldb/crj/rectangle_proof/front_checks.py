"""Verify expiry using explicit incidence products and graph prefix certificates."""
from collections import Counter, defaultdict
from itertools import product
import json
from random import Random

from .center_cases import matrix
from .debt_checks import _Trace
from .expanding_checks import _Observer
from .front_join import Future, solve
from .front_shapes import prices, settled
from .hot_shapes import _Unopened
from .walks import Snapshot


def _timeline(data, guard, inverse):
    """Reconstruct first arrival times using all graph witnesses and every obligation."""
    graph, left, right = data
    n, m = len(left), len(right)
    reference = _Trace(*data, inverse=inverse)
    lengths = [0]*(n+m)
    routes = [graph.route(side ^ int(inverse), key)
              for side, axis in enumerate((left, right)) for key in axis]
    log, info = [], (defaultdict(dict), defaultdict(dict))

    def round_at(i, j):
        for u in (i, n+j):
            side = int(u >= n)
            route = routes[u]
            _, v = route.events[lengths[u]]
            lengths[u] += 1
            if v is not None:
                info[side][v].setdefault(u-n*side, k)
            log.append((side ^ int(inverse), route.root, v, route.done(lengths[u])))

    def pending(i, j):
        return not reference.rules[i, n+j].decided(lengths[i], lengths[n+j])

    k = 0
    r = min(n, m)
    for j in range(r):
        round_at(j, j)
    tail, inserted = r-1, 0
    for k in range(max(n, m)):
        if k and tail >= k:
            available = ((len(log)-inserted)*guard[0]//guard[1] - inserted)//2
            while available and tail >= k:
                if pending(tail, tail):
                    round_at(tail, tail)
                    inserted += 2
                    available -= 1
                if not pending(tail, tail):
                    tail -= 1
        if k < n:
            for j in range(min(k, m)):
                while pending(k, j):
                    round_at(k, j)
        if k < m:
            for i in range(min(k, n)):
                while pending(i, k):
                    round_at(i, k)
        if k < r:
            while pending(k, k):
                round_at(k, k)
    return reference, log, info


def _weights(info):
    left, right = info
    useful, nominal = [], []
    for v in set(left).intersection(right):
        rows, cols = list(left[v].items())[1:], list(right[v].items())[1:]
        nominal.append(len(rows)*len(cols))
        useful.append(sum(max(i, j) >= max(p, q)
                          for (i, p), (j, q) in product(rows, cols)))
    incidences = sum(len(entries) for group in info for entries in group.values())
    return sorted(useful, reverse=True), sorted(nominal, reverse=True), incidences


def check(trial, width, matched, budget=None):
    peak = trial.get("peak_pairs", 0)
    if budget is not None and peak > budget:
        raise ArithmeticError("live pair budget exceeded")
    if (trial["sparse_pairs"] or trial.get("expired_pairs", 0) != trial.get("new_pairs", 0)
            or trial.get("extensions", 0) > trial.get("incidences", 0)):
        raise ArithmeticError("stale pairs or duplicate scans")
    if trial.get("overflow"):
        if peak != budget:
            raise ArithmeticError("premature denial")
        return
    paid, sparse = trial.get("paid", 0), trial.get("emitted", 0)
    incidences, potential = trial.get("incidences", 0), trial["potential"]
    if (not trial["residual"] <= potential <= (width+1)*trial["residual"] + incidences
            or trial.get("interior", 0) > potential or sparse > incidences + potential
            or trial.get("slot_scans", 0) > 6*incidences + 2*potential
            or trial["calls"] > matched + 3*paid//2 + sparse):
        raise ArithmeticError(("incorrect cost or transfer bound", trial))


def _audit(data, guard, counts, exhaustive=False):
    graph, a, b = data
    for inverse in (False, True):
        left, right = (b, a) if inverse else (a, b)
        ref, log, info = _timeline((graph, left, right), guard, inverse)
        useful, nominal, total = _weights(info)
        counts["timelines"] += 1
        plans = [(0, True, False), (1, False, True), (1, True, True),
                 (2, True, False), (4, False, False), (4, True, False)]
        for width, price, suffix in plans:
            peak = None
            sweep = exhaustive and width == 4
            budget = None
            while True:
                watch = _Observer(graph)
                trial = solve(watch, left, right, width=width, guard=guard, price=price,
                              suffix=suffix, inverse=inverse, budget=budget)
                if (trial["count"] != ref.scalar or watch.log != log
                        or not ref.opt <= trial["paid"] <= 2*ref.opt):
                    raise ArithmeticError(("wrong prefix execution", trial, ref.scalar))
                check(trial, width, min(len(a), len(b)), budget)
                if budget is None:
                    scores = useful if price else nominal
                    if (trial["useful"] != sum(useful) or trial["area"] != sum(scores)
                            or trial["residual"] != sum(scores[width:])
                            or trial.get("incidences", 0) != total):
                        raise ArithmeticError(("wrong cumulative score", trial, useful, nominal))
                    peak = trial.get("peak_pairs", 0)
                    counts.update(runs=1, switches=trial.get("replacements", 0),
                                  smaller=sum(useful) < sum(nominal), scalar=trial["count"])
                else:
                    if bool(trial.get("overflow")) != (budget < peak):
                        raise ArithmeticError("inconsistent exact peak")
                    counts.update(caps=1, fallbacks=trial.get("overflow", 0))
                if not sweep or peak == budget:
                    break
                budget = 0 if budget is None else budget+1
    return ref.opt


def graphs():
    tiny, random, adversarial = Counter(), Counter(), Counter()
    for mask in range(512):
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            _audit((matrix(3, mask), {1: 7, 2: 2, 3: 1}, right), (1, 4), tiny)
    rng = Random(8961)
    for _ in range(512):
        n = rng.randrange(4, 17)
        count = rng.randrange(min(n*n, 4*n)+1)
        graph = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), count)))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        _audit((graph, bag(), bag()), (2, 3), random)
    for n in (4, 6, 8, 12, 16):
        for late in (False, True):
            data = settled(n, late=late)
            optimum = _audit(data, (1, 4), adversarial, exhaustive=True)
            events, lower = prices(n, late)
            if optimum != lower or solve(*data)["paid"] != events:
                raise ArithmeticError("delayed optimum")
    return dict(tiny=tiny, seed=8961, random=random, delayed=adversarial)


def streams():
    rng = Random(45191)
    stats = Counter()
    n, values = 16, 5
    for width in (0, 1, 2, 4):
        for _ in range(36):
            operations = list(product(range(2), range(n), range(values)))
            rng.shuffle(operations)
            service = Future(width, Counter())
            seen = defaultdict(dict), defaultdict(dict)
            for i, (side, rank, v) in enumerate(operations):
                stage = i*n//len(operations)
                while service.front < stage:
                    service.expire(service.front)
                seen[side][v][rank] = stage
                service.add(side, rank, v)
                service.install((_Unopened, _Unopened))
                current, required = service.known.copy(), set()
                for x in range(values):
                    pairs = {(a, b) for a in seen[0][x] for b in seen[1][x] if max(a, b) >= stage}
                    required.update(pairs)
                    if x in service.labels:
                        current.update(pairs)
                if current != required:
                    raise ArithmeticError(("wrong surviving cells", width, stage, service.labels))
                stats.update(prefixes=1, pairs=len(current))
            costs, _, _ = _weights(seen)
            service.report()
            if sum(costs[width:]) != service.stats["residual"]:
                raise ArithmeticError("wrong abstract score")
            stats.update(streams=1, replacements=service.stats["replacements"])
    return dict(seed=45191, **stats)


def limits():
    data = settled(8, late=True)
    reference, log, _ = _timeline(data, (1, 4), False)
    stats = Counter()
    graph, left, right = data
    for budget in (0, 19, 20, None):
        for cap in range(len(log)+1):
            watch = _Observer(graph)
            result = solve(watch, left, right, budget=budget, width=4, cap=cap)
            if (watch.log != log[:cap//2*2] or result.get("peak_pairs", 0) > 20
                    or budget is not None and result.get("peak_pairs", 0) > budget
                    or result["count"] != (reference.scalar if cap == len(log) else None)):
                raise ArithmeticError("partial trajectory under independent limits")
            stats.update(cases=1, refused=result["count"] is None, fallback=result.get("overflow", 0))
    for bad in (True, -1, 0.5):
        try:
            solve(*data, budget=bad)
        except ValueError:
            stats["invalid"] += 1
            continue
        raise ArithmeticError("invalid storage cap")
    return stats


if __name__ == "__main__":
    print(json.dumps(dict(graphs=graphs(), streams=streams(), limits=limits()), indent=2, sort_keys=True))
