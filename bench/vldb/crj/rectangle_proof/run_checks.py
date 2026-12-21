"""Exhaustive interval, prefix price and paid-order checks."""
from collections import Counter
from itertools import permutations
import json
from random import Random

from .center_cases import matrix
from .expanding_checks import _Observer
from .front_checks import _timeline, _weights
from .lane_join import solve as individual
from .run_audit import audit, verify
from .run_join import Runs, solve
from .run_shapes import calls, padded, prices
from .walks import Snapshot


def check(trial, width, matched, compressed, *, jump=True):
    s = Counter(trial)
    count, scans, released = s["incidences"], s["stamp_scans"], s["intervals"]
    if (s["activated"] != count or s["sparse_pairs"] or not count <= s["paid"]
            or not 0 <= s["popped"] <= s["pushed"]
            or not s["pushed"]+s["coalesced"] <= scans <= released <= s["run_area"]
            or not released <= s["offered"] <= s["point_area"]
            or s["run_area"] > s["point_area"] or s["initial"] > count
            or s["price_initial"] > count or s["queued"] > 2*count
            or s["slot_scans"] > 6*count+2*s["potential"]
            or not s["residual"] <= s["potential"] <= (width+1)*s["residual"]+count
            or compressed and (released > s["potential"] or s["run_area"] != s["area"])
            or not compressed and s["offered"] > s["potential"]+count):
        raise ArithmeticError(("incidence bound", trial))
    if jump and (s["jumps"] > scans or s["calls"] > matched+s["paid"]//2+count+scans+s["raw_scans"]):
        raise ArithmeticError(("skip bound", trial))


def _audit(data, guard, stats):
    graph, a, b = data
    plans = ((0, True, (1, 1)), (1, False, (7, 5)), (2, True, (2, 1)), (4, True, (1, 3)))
    for inverse in (False, True):
        left, right = (b, a) if inverse else (a, b)
        ref, log, info = _timeline((graph, left, right), guard, inverse)
        useful, _, count = _weights(info)
        stats["timelines"] += 1
        for width, compressed, tariff in plans:
            previous = None
            for jump, suffix in ((False, False), (True, False), (True, True)):
                watch = _Observer(graph)
                result = audit(watch, left, right, guard=guard, width=width, compressed=compressed,
                               jump=jump, suffix=suffix, inverse=inverse, tariff=tariff)
                check(result, width, min(len(a), len(b)), compressed, jump=jump)
                s = Counter(result)
                if (watch.log != log or result["count"] != ref.scalar
                        or count != s["incidences"] or s["point_area"] > sum(useful)+count
                        or s["residual"] > sum(useful[width:])+count
                        or not ref.opt <= result["paid"] <= 2*ref.opt):
                    raise ArithmeticError(("wrong replay", result))
                if jump and not suffix:
                    if (s["calls"] > previous["calls"] or s["oracle"] > previous["oracle"]
                            or any(s[k] != previous[k] for k in
                                   ("stamp_scans", "raw_scans", "clock", "labels", "potential"))):
                        raise ArithmeticError(("charged work changed", previous, result))
                    stats["saved_calls"] += previous["calls"]-s["calls"]
                if jump and suffix:
                    stats.update(extra_suffix_calls=max(0, s["calls"]-previous["calls"]),
                                 fewer_suffix_calls=max(0, previous["calls"]-s["calls"]))
                previous = s
                stats.update(runs=1, **{k: s[k] for k in
                             ("strips", "tests", "queued", "replacements", "paused", "jumps",
                              "deferred", "pushed", "popped", "coalesced", "tight", "partial")})


def graphs():
    totals, random = Counter(), Counter()
    for mask in range(512):
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            _audit((matrix(3, mask), {1: 7, 2: 2, 3: 1}, right), (1, 4), totals)
    rng = Random(58184)
    for _ in range(384):
        n = rng.randrange(4, 15)
        count = rng.randrange(min(n*n, 4*n)+1)
        graph = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), count)))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        _audit((graph, bag(), bag()), (2, 3), random)
    return dict(tiny=totals, random=random, seed=58184)


def intervals():
    steps = 0
    for ranks in permutations(range(7)):
        support = Runs()
        for i, rank in enumerate(ranks, 1):
            support.add(rank)
            verify(support, ranks[:i])
            steps += 1
    return steps


def padded_controls():
    checks, runs = 0, 0
    for k in range(1, 6):
        for n in range(3*k, 3*k+4):
            for striped in (False, True):
                data = padded(n, k, striped=striped)
                ref, log, _ = _timeline(data, (0, 1), False)
                if (len(log), ref.opt) != prices(n, k) or ref.scalar != n**2:
                    raise ArithmeticError("padding optimum")
                checks += 1
                for width in (0, k-1):
                    old = individual(*data, width=width, guard=(0, 1))
                    for compressed in (True, False):
                        for jump in (True, False):
                            graph, left, right = data
                            watch = _Observer(graph)
                            result = audit(watch, left, right, guard=(0, 1), width=width,
                                           compressed=compressed, jump=jump)
                            check(result, width, n, compressed, jump=jump)
                            if (watch.log != log or result["count"] != ref.scalar
                                    or not compressed and not jump and old["calls"] != result["calls"]):
                                raise ArithmeticError("padding schedule")
                            if k >= 3 and width == k-1 and compressed:
                                predicted = calls(n, k, striped)
                                if (result["calls"] != predicted["jump" if jump else "point"]
                                        or result["labels"] != list(reversed(range(1, k)))
                                        or any(result[key] != predicted["releases"] for key in
                                               ("intervals", "stamp_scans", "oracle", "residual"))):
                                    raise ArithmeticError(("padded formula", predicted, result))
                            runs += 1
    return dict(checks=checks, runs=runs)


def limits():
    data = padded(12, 3)
    ref, log, _ = _timeline(data, (1, 4), False)
    totals = Counter()
    for compressed in (True, False):
        for suffix in (True, False):
            for cap in range(len(log)+1):
                graph, left, right = data
                watch = _Observer(graph)
                trial = solve(watch, left, right, suffix=suffix, compressed=compressed, cap=cap)
                if (watch.log != log[:cap//2*2]
                        or trial["count"] != (ref.scalar if cap == len(log) else None)):
                    raise ArithmeticError("invalid refusal")
                totals.update(runs=1, refused=trial["count"] is None)
    return totals


if __name__ == "__main__":
    print(json.dumps(dict(intervals=intervals(), graphs=graphs(), padded=padded_controls(),
                          limits=limits()), indent=2, sort_keys=True))
