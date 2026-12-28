"""Check exact lower and upper bounds without importing the search or its LP."""

from fractions import Fraction
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from direct import project, excludes
from problem import selection
from study import after, emit, read, ROOT


def entries(path):
    wire = path.read_bytes()
    rows = [json.loads(r) for r in wire.splitlines()]
    assert emit(rows) == wire
    assert all(type(i) is int and 0 <= i < 40 for i, *_ in rows)
    ids = [r[0] for r in rows]
    assert ids == sorted(set(ids))
    return rows


def proof(path):
    evidence = {}
    for i, coeff, groups in entries(path):
        weights = dict(coeff)
        assert sorted(weights.items()) == list(map(tuple, coeff))
        assert all(type(g) is list and g == sorted(set(g)) and g for g in groups)
        evidence[i] = (weights, groups)
    return evidence


def cases(root):
    prices = read(root / "prices.jsonl")
    for (i, p), rates in zip(after(), prices, strict=True):
        yield i, p, p.prices(rates)


def lower(root):
    # No feasible plan, search history or mixture is available to this step.
    obstruction = proof(root / "exclude.jsonl")
    for i, p, z in cases(root):
        weights, groups = obstruction.get(i, ({}, []))
        value, need, best = project(p, z, weights, groups)
        strict = excludes(need, best)
        assert strict == (i in obstruction)
        assert not strict or value % 8 == 0
        row = dict(
            index=i,
            priced=value,
            ceiling=(value + 7) // 8,
            certified=(value + int(strict) + 7) // 8,
        )
        if strict:
            row.update(required=need, maximum=best)
        yield row


def profile(p, starts):
    """Recompute a legal trajectory, allowing peaks above the slot budget."""
    active = {}
    used = set(selection(starts, len(p.items)))
    assert used <= p.after.keys()
    loads = []
    cost = 0
    for t, requests in enumerate(p.batches):
        if t == p.switch:
            assert not (p.dirty & active.keys())
            cost += len(active)
        misses = []
        for j in requests:
            key = p.items[j][1]
            if key in active:
                assert active.pop(key) == j
            else:
                misses.append(key)
                cost += int(j in used)
        cost += p.pay(misses)
        for j in requests:
            if j in used:
                key = p.items[j][1]
                assert key not in active
                active[key] = p.after[j]
                used.remove(j)
        loads.append(len(active))
    assert not active and not used
    return cost, loads


def upper(p, z, bound, paths):
    """A mixture caps even the best nonnegative real price vector."""
    charge = mass = 0
    expected = [0] * len(z)
    seen = set()
    peak = 0
    for frac, ids in paths:
        w = Fraction(frac)
        assert w > 0 and frac == str(w)
        mass += w
        v, loads = profile(p, ids)
        assert tuple(ids) not in seen
        seen.add(tuple(ids))
        charge += w * v
        assert 8 * v + sum((a - p.slots) * b for a, b in zip(loads, z, strict=True)) == bound
        expected = [x + a * w for x, a in zip(expected, loads, strict=True)]
        peak = max(peak, max(loads))
    assert mass == 1 and max(expected) <= p.slots and 8 * charge == bound
    return peak


def review(root):
    rows = list(lower(root))
    mixtures = dict(entries(root / "mixtures.jsonl"))
    carry = read(ROOT / "carry.jsonl")
    reset = read(ROOT / "reset.jsonl")
    for row, (i, p, z), a, b in zip(rows, cases(root), carry, reset, strict=True):
        assert row["index"] == i
        keep = a["keep"]
        restart = b["keep"]
        half = len(p.items) // 2
        selection(restart, half)
        twice = restart + [j + half for j in restart]
        new = p.primal(keep)
        old = p.primal(twice)
        assert not old["validation"] and new["cost"] <= old["cost"]
        assert new["cost"] == row["certified"]
        paths = mixtures.get(i, [["1", keep]])
        assert (len(paths) > 1) == (i in mixtures)
        row.update(
            reset=old["cost"],
            schedule=new,
            paths=len(paths),
            price_count=sum(bool(v) for v in z),
            requests=len(p.items),
            changed=len(p.dirty),
            relaxed_peak=upper(p, z, row["priced"], paths),
        )
    totals = {
        k: sum(r[k] for r in rows)
        for k in (
            "reset",
            "priced",
            "ceiling",
            "certified",
            "requests",
            "changed",
            "price_count",
        )
    }
    totals.update(
        direct=sum(r["priced"] == 8 * r["certified"] for r in rows),
        rounding=sum(r["priced"] % 8 != 0 for r in rows),
        exclusions=sum("required" in r for r in rows),
        mixtures=len(mixtures),
        primal=sum(r["schedule"]["cost"] for r in rows),
    )
    return dict(totals=totals, rows=rows)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    print(json.dumps(review(Path(sys.argv[1])), indent=2, sort_keys=True))
