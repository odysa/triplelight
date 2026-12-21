"""Exhaustive ordered event, ownership and independent minimum audits."""
from collections import Counter
from functools import partial
from itertools import product
import json
from random import Random

from ..oracle.cut import minimum
from .center_cases import matrix
from .front_checks import _timeline
from .rectangle_checks import _staircase
from .walks import Snapshot
from .witness_audit import Audit, Price, Watch
from .witness_join import solve


def reference(data, order, star, inverse, guard):
    g, a, b = data
    if order == "ends":
        ref, log, _ = _timeline(data, guard, inverse)
        return ref.scalar, ref.opt, log
    closure = g.closure(a, not star, inverse)
    count = sum(a[s]*b[t] for s, t in product(a, b) if t in closure[s])
    rules = {(s, t): _staircase(g, (), s, t, not star, inverse, "meeting")
             for s, t in product(a, b)}
    limit = minimum(rules).cost
    log, x, y = [], Counter(), Counter()
    for (s, t), rule in rules.items():
        f, r = g.paths(s, t, inverse)
        while not rule.decided(x[s], y[t]):
            for side, role, levels in ((0, f, x), (1, r, y)):
                i = levels[role.root]
                _, v = role.events[i]
                levels[role.root] += 1
                log.append((side ^ int(inverse), role.root, v, role.done(i+1)))
    return count, limit, log


def _check(data, order, star, inverse, totals, *, broad, guard=(1, 4)):
    g, a, b = data
    exact, price, events = reference(data, order, star, inverse, guard)
    if not price <= len(events) <= 2*price:
        raise ArithmeticError("wrong paired envelope")
    totals.update(cuts=1, pairs=len(a)*len(b), optimum=price, events=len(events))
    modes = [("defer", "both"), ("defer", "seed")]
    if broad:
        modes += [(arm, "both") for arm in ("sample", "off", "fixed", "eager", "lean", "memo")]
        modes += [("defer", direct) for direct in ("none", "old", "fresh")]
    for arm, direct in modes:
        seen, audit = Watch(g), Price()
        result = Counter(solve(seen, a, b, order=order, star=star, inverse=inverse, guard=guard,
                               mode=arm, direct=direct, roster=partial(Audit, audit=audit)))
        if result["count"] != exact or seen.log != events:
            raise ArithmeticError(("wrong paid or bag result", arm, direct, exact, data, result))
        if arm in ("defer", "sample") and (
                result["dynamic_opt"] != audit.minimum or result["tail_scans"] != audit.work["tail"]
                or result["extra_hits"] != audit.work["extra"]):
            raise ArithmeticError(("dynamic discrepancy", audit.work, result))
        if arm == "defer" and direct == "both":
            prior = result
        if direct == "seed" and (result["calls"] != prior["calls"]
                                 or result["seed_scans"] > result["registered"]):
            raise ArithmeticError("one-sided root exposure failed")
        if arm in ("lean", "memo") and (
                result["tail_scans"]+result["guard_saved"] != prior["tail_scans"]
                or any(result[k] != prior[k] for k in ("moves", "calls", "paid"))):
            raise ArithmeticError("covered tail omission changed search")
        if direct in ("both", "seed") and arm != "off":
            if 2*result["calls"] > len(events) or result["free_contacts"]:
                raise ArithmeticError("unpaid claim")
            totals.update(funded=1, tight=0 < 2*result["calls"] == len(events))
        totals.update(runs=1)
        if arm == "defer" and direct == "both":
            totals.update(calls=result["calls"], tails=result["tail_scans"],
                          dynamic=audit.minimum, **{"dense_"+k: v for k, v in audit.work.items()})


def exhaustive():
    rows, ends, star = Counter(), Counter(), Counter()
    for mask in range(512):
        graph = matrix(3, mask)
        for lmask, rmask in product(range(1, 8), repeat=2):
            left = {j+1: j+3 for j in range(3) if lmask & (1 << j)}
            right = {j+1: 5-j for j in range(3) if rmask & (1 << j)}
            data = graph, left, right
            for order, identity, totals in (("row", False, rows), ("ends", False, ends),
                                             ("row", True, star)):
                _check(data, order, identity, False, totals, broad=lmask == rmask == 7)
    return dict(rows=rows, ends=ends, star=star)


def seeded():
    totals = Counter()
    rng = Random(54127)
    for _ in range(128):
        n = rng.randint(3, 13)
        g = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), rng.randint(0, n*n))))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        data = g, bag(), bag()
        for order, star in (("row", True), ("row", False), ("ends", False)):
            _check(data, order, star, True, totals, broad=True, guard=(2, 3))
    return dict(seed=54127, cases=totals)


if __name__ == "__main__":
    print(json.dumps(dict(seeded=seeded(), exhaustive=exhaustive()), sort_keys=True, indent=2))
