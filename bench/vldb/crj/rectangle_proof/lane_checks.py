"""Check stamp timing, the restricted optimum, both directions and cap failures."""
from collections import Counter
from itertools import product
import json
from random import Random

from .center_cases import matrix
from .expanding_checks import _Observer
from .front_checks import _timeline, _weights
from .front_join import solve as explicit
from .front_shapes import settled
from .lane_join import solve
from .lane_oracle import audit, dynamic, minimum
from .lane_shapes import prices, unmatched
from .walks import Snapshot


TARIFFS = ((1, 1), (2, 1), (1, 3), (7, 5))


def check(result, width, matched):
    count = result.get("incidences", 0)
    scans, offered = result.get("stamp_scans", 0), result.get("offered", 0)
    paid, spent = result["paid"], result["potential"]
    if (result["sparse_pairs"] or count != result.get("activated", 0)
            or result.get("initial", 0) > count or result.get("queued", 0) > 2*count
            or not result["residual"] <= spent <= (width+1)*result["residual"]+count
            or not scans <= offered <= count+spent
            or result.get("unique_marks", 0) > scans
            or result.get("slot_scans", 0) > 6*count+2*spent
            or result.get("corner_tests", 0) > 2*count + 4*matched
            or result["calls"] > matched + paid//2 + count + offered):
        raise ArithmeticError(("work bound", result))


def _replay(data, guard, stats):
    graph, a, b = data
    for inverse in (False, True):
        left, right = (b, a) if inverse else (a, b)
        ref, log, info = _timeline((graph, left, right), guard, inverse)
        useful, full, count = _weights(info)
        for width, price, suffix in ((0, True, False), (1, False, False),
                                     (2, True, True), (4, True, False)):
            options = dict(width=width, guard=guard, inverse=inverse, suffix=suffix, price=price)
            base = explicit(graph, left, right, **options)
            stats["references"] += 1
            for tariff in TARIFFS:
                watcher = _Observer(graph)
                trial = audit(watcher, left, right, tariff=tariff, **options)
                check(trial, width, min(len(left), len(right)))
                if (watcher.log != log or trial["count"] != ref.scalar
                        or trial["calls"] != base["calls"] or trial["labels"] != base["labels"]
                        or trial["potential"] != base["potential"]
                        or trial.get("offered", 0) > base.get("emitted", 0)
                        or trial.get("unique_marks", 0) > base.get("new_pairs", 0)
                        or trial.get("incidences", 0) != count
                        or trial["residual"] != sum((useful if price else full)[width:])
                        or not ref.opt <= trial["paid"] <= 2*ref.opt):
                    raise ArithmeticError(("changed schedule", base, trial, ref.scalar))
                stats.update(runs=1, **{k: trial.get(k, 0) for k in
                             ("dp_strips", "partial", "ratio_tight", "better", "tests",
                              "queued", "replacements", "paused", "oracle")})


def graphs():
    tiny, random = Counter(), Counter()
    for mask in range(512):
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            _replay((matrix(3, mask), {1: 7, 2: 2, 3: 1}, right), (1, 4), tiny)
    rng = Random(91213)
    for _ in range(384):
        n = rng.randrange(4, 15)
        count = rng.randrange(min(n*n, 4*n)+1)
        graph = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), count)))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        _replay((graph, bag(), bag()), (2, 3), random)
    return dict(tiny=tiny, seed=91213, random=random)


def endpoints():
    for n in range(3, 13):
        for hub in (True, False):
            data = unmatched(n, hub=hub)
            reference, _, _ = _timeline(data, (1, 4), False)
            paid, opt, count = prices(n, hub)
            if (reference.opt, reference.scalar) != (opt, count):
                raise ArithmeticError("wrong optimum")
    rows = []
    for n in (3, 4, 8, 64, 512, 4096):
        for hub in (True, False):
            data = unmatched(n, hub=hub)
            tariff = (1, 1) if hub else (2, 1)
            out = audit(*data, tariff=tariff, verify=n <= 64)
            bad = solve(*data, mode="reset", tariff=tariff)
            paid, opt, count = prices(n, hub)
            if (out["count"], out["paid"], bad["count"], bad["paid"]) != (count, paid, count, paid):
                raise ArithmeticError("wrong stream")
            if hub:
                if not out["stamp_scans"] == out["raw_scans"] == out["oracle"] == n-1:
                    raise ArithmeticError("missed endpoint")
            elif (out["oracle"] != 2 or out["stamp_scans"] != 1 or out["raw_scans"] != 1
                  or bad["raw_scans"] != n-1 or bad.get("stamp_scans")):
                raise ArithmeticError("credit control")
            rows.append(dict(n=n, hub=hub, optimum=opt, tariff=tariff, race=out, reset=bad))
    return rows


def caps():
    graph, left, right = settled(8, late=True)
    ref, log, _ = _timeline((graph, left, right), (1, 4), False)
    totals = Counter()
    for tariff in TARIFFS:
        for cap in range(len(log)+1):
            watch = _Observer(graph)
            row = solve(watch, left, right, cap=cap, tariff=tariff, width=4)
            if (watch.log != log[:cap//2*2]
                    or row["count"] != (ref.scalar if cap == len(log) else None)):
                raise ArithmeticError("partial answer")
            totals.update(runs=1, refused=row["count"] is None)
    for bad in ((1, 0), (False, 3), (1.0, 1), (-1, 2)):
        try:
            solve(graph, left, right, tariff=bad)
        except ValueError:
            totals["invalid"] += 1
            continue
        raise ArithmeticError("invalid price")
    return totals


def allocations():
    rows = []
    for n in range(1, 9):
        count, equal = 0, 0
        sums = [0]*(2*n)
        for sequence in product(range(2), repeat=2*n):
            slots = [[], []]
            for t, k in enumerate(sequence, 1):
                if len(slots[k]) < n:
                    slots[k].append(t)
            values = [v for stack in slots for v in stack]
            total = sum(values) + (2*n+1)*(2*n-len(values))
            if total < n*(2*n+1):
                raise ArithmeticError("missed lower bound")
            if len(values) == 2*n:
                count += 1
                for i, value in enumerate(values):
                    sums[i] += value
            equal += total == n*(2*n+1)
        if count != equal or any(v*(n+1) != count*(i%n+1)*(2*n+1) for i, v in enumerate(sums)):
            raise ArithmeticError("not an equalizer")
        rows.append(dict(n=n, schedules=4**n, shuffles=count, sums=sums))
    return rows


def arbitrary():
    stats = Counter()
    for thresholds in product(range(4), repeat=3):
        for raw in product(range(4), repeat=3):
            requests = [(3, b, h) for b, h in zip(thresholds, raw)]
            for write, probe in TARIFFS:
                best, prefix = minimum(requests, write, probe)
                if best != dynamic(requests, write, probe):
                    raise ArithmeticError("unmatched cut")
                stats.update(cases=1, mixed=0 < prefix < 3)
    return stats


if __name__ == "__main__":
    print(json.dumps(dict(graphs=graphs(), endpoints=endpoints(), limits=caps(), bounded=allocations(),
                          abstract=arbitrary()), sort_keys=True, indent=2))
