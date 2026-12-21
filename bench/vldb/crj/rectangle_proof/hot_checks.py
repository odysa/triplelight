"""Check the changing join by full staircase replay and separate stream identities."""
from collections import Counter
from itertools import product
import json
from random import Random

from .center_cases import matrix
from .debt_checks import _Trace
from .expanding_checks import _Observer
from .hot_join import Registry, solve
from .hot_shapes import alternating, bookends, rising
from .strip_index import Packed
from .two_ends import _Axis
from .two_ends_checks import _by_role, _dense
from .walks import Snapshot


def certify(log, trial, width, matches, *, margin=True, budget=None):
    """Count independent incidences and full final products from observed events."""
    if budget is not None and trial.get("emitted", 0) > budget:
        raise ArithmeticError("pair budget exceeded")
    if trial.get("overflow"):
        if budget is None or trial.get("emitted", 0) + trial["denied_batch"] <= budget:
            raise ArithmeticError("false pressure")
        return
    sides = [Counter(), Counter()]
    for (d, _), entries in _by_role(log).items():
        sides[d].update({v for v, _ in entries if v is not None})
    left, right = sides
    total = sum(left.values()) + sum(right.values())
    border = sum(left[v]+right[v]-1 for v in set(left).intersection(right))
    scores = {v: (left[v]-1)*(right[v]-1) for v in set(left).intersection(right)}
    tail = sum(sorted(scores.values(), reverse=True)[width:])
    stored, emitted = trial.get("interior", 0), trial.get("emitted", 0)
    if (total != trial.get("incidences", 0) or border < trial.get("emissions", 0)
            or stored + trial.get("emissions", 0) != emitted or not tail <= stored <= sum(scores.values())
            or sum(scores.values()) != trial["area"] or tail != trial["residual"]
            or stored > (width+1)*tail + margin*total or trial["sparse_pairs"] > emitted
            or trial["calls"] > matches + 3*len(log)//2 + emitted
            or margin and trial.get("slot_scans", 0) > 6*total + 2*stored):
        raise ArithmeticError(("price or support discrepancy", trial, sum(scores.values()), tail))
    chosen = set(trial["labels"])
    if len(chosen) != min(width, sum(x > 0 for x in scores.values())):
        raise ArithmeticError("vacancy")
    if width:
        for v, z in scores.items():
            if z and v not in chosen and z > min(scores[w] for w in chosen) + margin*(left[v]+right[v]):
                raise ArithmeticError("admissible label omitted")


def _run(data, guard, counters):
    graph, left, right = data
    ref = _Trace(*data)
    log, common, inserted, cut = _dense(data, ref, guard)
    variants = [(0, True, False, None), (1, False, True, None), (1, True, True, None),
                (2, True, False, 5), (6, True, False, None)]
    counters["cases"] += 1
    for width, margin, suffix, budget in variants:
        for reverse in (False, True):
            observed = _Observer(graph)
            a, b = (right, left) if reverse else (left, right)
            trial = solve(observed, a, b, guard=guard, inverse=reverse, width=width, margin=margin,
                          suffix=suffix, budget=budget)
            if (not reverse and observed.log != log or _by_role(observed.log) != _by_role(log)
                    or trial["count"] != ref.scalar or trial["paid"] != len(log)
                    or (trial["common"], trial["early"], trial["cut"]) != (common, inserted, cut)
                    or not ref.opt <= trial["paid"] <= 2*ref.opt):
                raise ArithmeticError(("event or answer discrepancy", trial, ref.scalar))
            certify(observed.log, trial, width, min(len(left), len(right)), margin=margin, budget=budget)
            counters.update(runs=1, denied=trial.get("overflow", 0), swaps=trial.get("replacements", 0),
                            omissions=trial["omitted"], paused=trial["paused"], closed=trial["closed_pairs"])


def graphs():
    tiny, random = Counter(), Counter()
    for mask in range(512):
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            _run((matrix(3, mask), {1: 7, 2: 2, 3: 1}, right), (1, 4), tiny)
    rng = Random(18441)
    for _ in range(512):
        n = rng.randrange(4, 17)
        count = rng.randrange(min(n*n, 4*n)+1)
        graph = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), count)))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        _run((graph, bag(), bag()), (2, 3), random)
    return dict(tiny=tiny, seed=18441, random=random)


def _orders(remaining=(3, 3, 2, 2), prefix=()):
    if not any(remaining):
        yield prefix
    for i, left in enumerate(remaining):
        if left:
            yield from _orders(remaining[:i] + (left-1,) + remaining[i+1:], (*prefix, i))


def incidence_orders():
    """Two overlapping labels. Each arrival can expose several covered pairs."""
    counts = Counter()
    for order in _orders():
        for margin in (False, True):
            service = Registry(1, Counter(), margin=margin)
            reached = [[[], []], [[], []]]
            for step in order:
                label, side = divmod(step, 2)
                seen = reached[label][side]
                rank = len(seen) + label
                seen.append(rank)
                service.add(side, rank, label)
                full = set().union(*(set(product(*roles)) for roles in reached))
                current = service.known.copy()
                for v in service.labels:
                    current.update(product(*reached[v]))
                if current != full:
                    raise ArithmeticError((order, full, current))
                counts["prefixes"] += 1
            counts.update(orders=1, replacements=service.stats["replacements"])
    return counts


def active_slots():
    """Alternate both shores in a round and compare every surviving rank."""
    rng = Random(47519)
    result = Counter()
    n, labels = 18, 5
    for width in (1, 2, 4):
        for _ in range(24):
            stats = Counter()
            service = Registry(width, stats)
            axes = [_Axis([None]*n, dict.fromkeys(range(n), 1), Packed, width, stats) for _ in range(2)]
            orders = [list(product(range(n), range(labels))) for _ in axes]
            known = [[set() for _ in range(n)] for _ in axes]
            for axis, order in zip(axes, orders):
                rng.shuffle(order)
                for i in range(n):
                    axis.add(i, 0)
                axis.used = n

            def mask(seen):
                return sum(1 << i for i, v in enumerate(service.labels) if v in seen)

            for step, pair in enumerate(zip(*orders)):
                for side, (index, v) in enumerate(pair):
                    service.add(side, index, v)
                    known[side][index].add(v)
                service.install(axes)
                for side, (i, _) in enumerate(pair):
                    axis = axes[side]
                    if axis.closed[i] is None:
                        axis.refresh(i, mask(known[side][i]))
                    if step % 8 == 7:
                        j = step//8
                        axis.closed[j] = step
                        axis.remove(j)
                    for c in range(1 << width):
                        first = rng.randrange(n+1)
                        axis.slots.start(first)
                        expected = [j for j in range(first, n)
                                    if axis.closed[j] is None and not mask(known[side][j]) & c]
                        if any(axis.slots.take(c) != j for j in (*expected, n)):
                            raise ArithmeticError("incorrect successor after slot reassignment")
                        result["suffixes"] += 1
                for i, a in enumerate(known[0]):
                    for j, b in enumerate(known[1]):
                        actual = bool(a & b)
                        observed = (i, j) in service.known or bool(mask(a) & mask(b))
                        if observed != actual:
                            raise ArithmeticError("lost meeting after slot reassignment")
                result["pairs"] += n*n
            result.update(streams=1, replacements=stats["replacements"])
    return dict(seed=47519, **result)


def limits():
    data = bookends(32)
    graph, left, right = data
    reference = _Trace(*data)
    log, _, _, _ = _dense(data, reference, (1, 4))
    full = solve(*data)
    prices = Counter()
    for budget in range(full["emitted"]+1):
        observer = _Observer(graph)
        trial = solve(observer, left, right, budget=budget)
        if (observer.log != log or trial["count"] != reference.scalar
                or bool(trial.get("overflow")) != (budget < full["emitted"])):
            raise ArithmeticError("bad pressure response")
        certify(observer.log, trial, 2, 32, budget=budget)
        prices.update(runs=1, denied=trial.get("overflow", 0),
                      swaps_before_denial=trial.get("replacements", 0) if trial.get("overflow") else 0)
    for cap in range(len(log)+1):
        observer = _Observer(graph)
        trial = solve(observer, left, right, cap=cap)
        if (observer.log != log[:cap//2*2]
                or trial["count"] != (reference.scalar if cap == len(log) else None)):
            raise ArithmeticError("invalid cap")
        certify(observer.log, trial, 2, 32)
        prices.update(event_caps=1, refused=trial["count"] is None)
    for bad in (True, -1, 1.5):
        try:
            solve(*data, budget=bad)
        except ValueError:
            prices["invalid"] += 1
            continue
        raise ArithmeticError("bad budget accepted")
    return prices


if __name__ == "__main__":
    rows = dict(graphs=graphs(), orders=incidence_orders(), active=active_slots(), limits=limits(),
                ramp=[rising(k, n, margin=m) for k in (1, 2, 4, 6) for n in (8, 32, 128, 256)
                      for m in (False, True)],
                switches=[alternating(n, margin=m) for n in (16, 64, 256, 1024) for m in (False, True)])
    print(json.dumps(rows, sort_keys=True, indent=2))
