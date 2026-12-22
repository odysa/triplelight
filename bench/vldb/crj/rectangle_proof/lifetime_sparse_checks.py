"""Verify local terminal certificates, counterexamples and compressed strip jumps."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_sparse import Demand, Profile, run, verify
from .lifetime_sparse_chains import solve, supports
from .lifetime_sparse_forest import Plan
from .lifetime_sparse_terminals import check as check_pending


def _analytic(demand, steps):
    fees = ([0]*len(demand.rows), [0]*len(demand.cols))
    return Profile(demand, steps, fees)


def _orders(axis, other):
    # Independent predecessor sets in the literal cell graph.
    seen = {}
    bad = []
    for i, row in enumerate(axis):
        current = set()
        for j in row:
            current.update(seen.get(j, ()))
            if j == row[-1]:
                if len(current) < i:
                    bad.append(i)
                current.add(i)
            seen[j] = set(current)
    marks = Demand.exposed(axis)
    linked = all(left[-1] in right for left, right in zip(axis, axis[1:]))
    if bad != marks or bool(bad) == linked or len(seen) != len(other):
        raise ArithmeticError(("terminal exposure", axis, bad, marks))


def _all():
    stats = Counter()
    rng = Random(44017)
    for m, n in product(range(1, 4), repeat=2):
        cells = list(product(range(m), range(n)))
        for mask in range(1, 1 << len(cells)):
            selected = [(i, j) for t, (i, j) in enumerate(cells) if mask & (1 << t)]
            if len({i for i, _ in selected}) != m or len({j for _, j in selected}) != n:
                continue
            d = Demand(m, n, selected)
            try:
                tree_plan = Plan(d)
                stats["forests"] += 1
            except ValueError:
                tree_plan = None
            _orders(d.rows, d.cols)
            _orders(d.cols, d.rows)
            stats["domains"] += 1
            stats["linked"] += int(not (d.exposed(d.rows) or d.exposed(d.cols)))
            for case in range(10):
                if case < 2:
                    steps = {(i, j): (int(j == d.rows[i][0] and case == 0),
                                      int(i == d.cols[j][0] and case == 1)) for i, j in selected}
                else:
                    steps = {pair: (rng.randrange(12), rng.randrange(12)) for pair in selected}
                profile = _analytic(d, steps)
                if case > 4:
                    for rest, fees in zip(profile.rest, profile.fees, strict=True):
                        for k, amount in enumerate(fees):
                            rest[k] = rng.randrange(amount+1)
                    profile = Profile(d, steps, profile.rest)
                outcome = verify(profile)
                stats.update(outcome)
                if supports(d):
                    if solve(profile) != outcome["raw_opt"]:
                        raise ArithmeticError("offline block price")
                    stats["block_checks"] += 1
                if tree_plan:
                    ledger = tree_plan.price(profile)
                    if not max(ledger["local"], ledger["retention"]) <= outcome["raw_opt"] <= ledger["peak"]:
                        raise ArithmeticError("centroid lower bound")
                    stats.update({"forest_"+k: v for k, v in ledger.items()})
                    stats["forest_opt"] += outcome["raw_opt"]
    return stats


def _identity_terms(left, right):
    """Exactly the axis maxima omitted by an interior or trailing equality."""
    a, b = left[-1], right[-1]
    if a == b:
        return [len(left)-1], [len(right)-1]
    if a < b:
        return [], [i for i, value in enumerate(right) if i and value == a]
    return [i for i, value in enumerate(left) if i and value == b], []


def diagonal():
    stats = Counter()
    rng = Random(1907)
    domains = [tuple(i for i in range(6) if mask >> i & 1)
               for mask in range(1, 64) if mask.bit_count() > 1]
    for a, b in product(domains, repeat=2):
        m, n = len(a), len(b)
        d = Demand(m, n, ((i, j) for i in range(m) for j in range(n) if a[i] != b[j]))
        bad = d.exposed(d.rows), d.exposed(d.cols)
        if bad != _identity_terms(a, b):
            raise ArithmeticError(("equality exposure", a, b))
        values = {cell: (rng.randrange(13), rng.randrange(17)) for cell in d.positions()}
        p = Profile(d, values, ((0,)*m, (0,)*n))
        target = max((p.fees[t][i] for t in (0, 1) for i in bad[t]), default=0)
        if check_pending(p) != target:
            raise ArithmeticError(("simultaneous equality exposure", a, b, target))
        stats["cases"] += 1
        stats[f"exposed_{sum(map(len, bad))}"] += 1
    return stats


def _leaf(n, delayed):
    """One broken column-terminal link and no broken row links."""
    # A second initial all-column row makes each exposed fee survive
    # another real payment, defeating the terminal clipping variant.
    cut = 2 if delayed else 1
    m = n+cut-1
    cells = [(i, j) for i in range(cut) for j in range(n)]
    cells.extend((i, j) for i in range(cut, m) for j in (0, n-1))
    d = Demand(m, n, cells)
    steps = {(i, j): (int(i >= cut and j == 0), int(i == 0 and 0 < j < n-1)) for i, j in cells}
    return _analytic(d, steps)


def _band(n, width):
    d = Demand(n, n, ((i, j) for i in range(n)
                       for j in range(max(0, i-width), min(n, i+width+1))))
    if d.exposed(d.rows) or d.exposed(d.cols):
        raise ArithmeticError("missing a terminal link")
    steps = {(i, j): (1+i % 7, 1+(i+j) % 11) for i, j in d.positions()}
    return _analytic(d, steps)


def _large():
    for n in (4, 5, 7, 8, 127, 32768):
        for label in ("leaf", "band", "delayed"):
            p = _band(n, 2) if label == "band" else _leaf(n, label == "delayed")
            stats = {"risk": p.risk()}
            if n <= 8:
                stats["cuts"] = verify(p)
            for clip, tie in product((False, True), (0, 1)):
                cuts = run(p.support, p.pay, tie, clip=clip)
                stats[("clip" if clip else "plain")+str(tie)] = cuts
                if label == "leaf":
                    expected = (1+tie) if clip else n-1
                    if cuts["actual"] != expected:
                        raise ArithmeticError(("leaf price", n, clip, tie, cuts))
            yield f"{label}-{n}", stats


if __name__ == "__main__":
    print(json.dumps(dict(all=_all(), diagonal=diagonal(), profiles=dict(_large())),
                     indent=2, sort_keys=True))
