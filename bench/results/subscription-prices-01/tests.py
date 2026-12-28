"""Small independent enumeration, rejection checks and witness ablations."""

from functools import lru_cache
from itertools import product
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from problem import Problem
from columns import profiles
from direct import project, excludes
from finder import search
from verify import cases, proof, upper
from envelope import envelope, links, LIMIT
from hull import support, mixture


@lru_cache(maxsize=None)
def rental(missing, h, w):
    # Enumerate all scan subsets, then pay singletons for anything uncovered.
    return min(
        sum(c * (w + 1) for c in take[:h])
        + sum(c * (h + 1) for c in take[h:])
        + 2 * sum(not take[k // w] and not take[h + k % w] for k in missing)
        for take in product([0, 1], repeat=h + w)
    )


def exhaustive(p, z):
    result = []
    for choose in product([False, True], repeat=len(p.before)):
        hits = {j for j, b in zip(p.before, choose, strict=True) if b}
        load = [0] * len(z)
        for j in hits:
            for t in p.span(j):
                load[t] += 1
        starts = {p.before[j] for j in hits}
        cost = len(starts - hits) + len(hits & p.taxed)
        for batch in p.batches:
            missing = tuple(p.items[j][1] for j in batch if j not in hits)
            cost += rental(missing, p.h, p.w)
        ok = max(load) <= p.slots
        if ok:
            assert p.primal(sorted(starts))["cost"] == cost
        dual = 8 * cost + sum(q * (k - p.slots) for q, k in zip(z, load, strict=True))
        result.append((dual, load, hits, cost, ok))
    return result


def comparison(p, z, result, g, h):
    # Shortest trajectories via exhaustive schedules. Allow independent
    # parity bits of slack on every checked, unpriced cut.
    price = min(row[0] for row in result)
    active = sorted(set(sum(h, [])))
    lifted = []
    vals = []
    for v, load, _, _, _ in result:
        for picks in product((0, 1), repeat=len(active)):
            x = load.copy()
            for t, b in zip(active, picks, strict=True):
                x[t] += b
            if all(sum(x[t] - p.slots for t in group) % 2 == 0 for group in h):
                lifted.append(v + sum(z[t] * (x[t] - load[t]) for t in active))
                if lifted[-1] == price:
                    vals.append(sum(x[t] * w for t, w in g.items()))
    target = sum(g.values()) * p.slots
    high = max(vals, default=None)
    assert project(p, z, g, h) == (price, target, high)
    true = min(cost for _, _, _, cost, ok in result if ok)
    assert price + int(excludes(target, high)) <= 8 * true
    assert price <= min(lifted) <= 8 * true


def small():
    rng = Random(20261228)
    checked = faces = schedules = rules = prices = mixtures = rays = 0
    for h in (1, 2):
        for w in (1, 2, 3, 4):
            for _ in range(80):
                keys = range(h * w)
                n = rng.randrange(1, 4)
                left = 4
                rows = []
                for i in range(n):
                    take = rng.randint(1, min(len(keys), left - (n - i - 1)))
                    rows.append(tuple(rng.sample(keys, take)))
                    left -= take
                changed = [k for k in keys if rng.randrange(2)]
                p = Problem(h, w, rows, changed, slots=rng.randrange(5))
                z = rng.choices([0, 0, 0, 2, 4, 7, 8, 16, 24], k=2 * n)
                outcomes = exhaustive(p, z)
                schedules += len(outcomes)
                price = min(r[0] for r in outcomes)
                face = min(profiles(p, z), key=lambda a: a[0])
                assert face[0] == price
                if not p.rows:
                    caseset = [hits for v, _, hits, _, _ in outcomes if v == price]
                    assert face[1] == set.intersection(*caseset)
                    assert face[2].keys() == set.union(*caseset)
                    for j, related in face[2].items():
                        cohort = p.items[j][1] % w
                        must = set.intersection(*(h for h in caseset if j in h))
                        assert {x for x in must if p.items[x][1] % w == cohort} == related
                    for weights, groups in search(p, z, face):
                        comparison(p, z, outcomes, weights, groups)
                        rules += 1
                    faces += 1
                    # Every coordinate and every grid value against independent
                    # enumeration of schedules, service choices and cost.
                    base, curves = envelope(links(p), p.slots, z)
                    assert base == price
                    for t, row in enumerate(curves):
                        assert len(row) == LIMIT + 1
                        for a, cost in enumerate(row):
                            assert cost == min(
                                v + (a - z[t]) * (load[t] - p.slots) for v, load, *_ in outcomes
                            )
                            prices += 1
                    prob, ray = support(p, face, z)
                    if prob is not None:
                        upper(p, z, price, mixture(p, face, prob))
                        mixtures += 1
                    else:
                        # All current minimizers must improve at an infinitesimal step.
                        assert all(q > 0 or d >= 0 for q, d in zip(z, ray, strict=True))
                        assert (
                            min(
                                sum((v - p.slots) * d for v, d in zip(load, ray, strict=True))
                                for cost, load, *_ in outcomes
                                if cost == price
                            )
                            > 0
                        )
                        rays += 1
                for bits in range(3):
                    g = {
                        t: rng.choice([-1, 1]) if z[t] else -1
                        for t in rng.sample(range(len(z)), min(3, len(z)))
                    }
                    checks = [rng.sample(range(len(z)), rng.randint(1, 2)) for _ in range(bits)]
                    comparison(p, z, outcomes, g, checks)
                    checked += 1
    print(
        "small",
        checked,
        "projections,",
        schedules,
        "schedules,",
        faces,
        "equivalence faces,",
        rules,
        "extra proposals,",
        prices,
        "price trials,",
        mixtures,
        "mixtures,",
        rays,
        "rays",
    )


def drops(root):
    proofs = proof(root / "exclude.jsonl")
    for i, p, z in cases(root):
        if i not in proofs:
            continue
        weights, groups = proofs[i]
        value, b, h = project(p, z, weights, groups)
        assert excludes(b, h)
        scores = []
        for j in range(len(groups)):
            _, goal, best = project(p, z, weights, groups[:j] + groups[j + 1 :])
            assert not excludes(goal, best)
            scores.append(best)
        for j in weights:
            g = {k: v for k, v in weights.items() if k != j}
            _, goal, best = project(p, z, g, groups)
            assert not excludes(goal, best)
            scores.append(best)
        if len(groups) == 2:
            _, goal, best = project(p, z, weights, [sum(groups, [])])
            assert not excludes(goal, best)
            scores.append(best)
        print(i, "priced", value, "required", b, "attainable", h, "drop maxima", scores)


def refused(fn, *args):
    try:
        fn(*args)
    except AssertionError:
        return
    raise AssertionError("silently accepted")


def strict_example():
    p = Problem(1, 1, [(0,), (0,)], [0], slots=1)
    z = [0, 8, 0, 2]
    g = {0: -1, 2: -1, 3: 1}
    rows = exhaustive(p, z)
    comparison(p, z, rows, g, [])
    d, need, best = project(p, z, g, [])
    assert d == 38 and excludes(need, best)
    assert (d + 1 + 7) // 8 == (d + 7) // 8 == 5
    assert min(c for _, _, _, c, ok in rows if ok) == 6
    print("strict but insufficient", d, need, best)


def negative():
    p = Problem(1, 2, [(0,), (0,)], [0], slots=0)
    refused(p.primal, [0])
    refused(p.primal, [1])
    refused(p.primal, [0, 0])
    refused(p.prices, [[0, 2], [0, 2]])
    refused(project, p, [0, 0, 0, 0], {1: 1}, [])
    refused(project, p, [1, 0, 0, 0], {}, [[-1]])
    refused(project, p, [1, 0, 0, 0], {}, [[0]] * 3)
    refused(project, p, [-1, 0, 0, 0], {}, [])
    refused(project, p, [1], {}, [])
    price = project(p, [0] * 4, {}, [])[0]
    assert price + 8 < 8 * p.primal([])["cost"]
    two = [0] * 4
    # Correct average bill, violated expected capacity.
    refused(upper, p, two, price, [["1", [0, 2]]])

    q = Problem(1, 2, [(0,), (0,)], [0], slots=1)
    for paths in (
        [],
        [["1/2", [0, 2]]],
        [["1", [0, 2]], ["-1", [0]]],
        [["1/2", [0, 2]], ["1/2", [0, 2]]],
        [["1", [1]]],
        [["1", [0, 2, 3]]],
        [["1", []]],
    ):
        refused(upper, q, two, price, paths)
    print("rejected 17 malformed or infeasible examples and preserved a loose zero-price case")


def family():
    from problem import decode
    from verify import profile
    import json

    root = Path(__file__).resolve().parent / "family"
    raw = json.loads((root / "witness64.json").read_bytes())
    h, w, d = decode(raw["roster"])
    p = Problem(h, w, d, list(range(h * w)))
    stride = len(p.items) // 2
    prices = p.prices(raw["root"]["cuts"])[: p.switch] * 2
    bound = project(p, prices, {}, [])[0]
    assert bound == 8 * 424
    paths = []
    for letter in "ABUV":
        one = raw["starts"][letter]
        both = one + [j + stride for j in one]
        v, loads = profile(p, both)
        assert v == 2 * raw["costs"][letter] and loads == raw["loads"][letter] * 2
        if letter == "A":
            assert p.primal(both)["cost"] == 426
        paths.append(["1/2", both])
    for pair in (paths[:2], paths[2:]):
        assert upper(p, prices, bound, pair) > 64
    print("64 slots, two all-dirty editions, supremum 424, feasible 426")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    small()
    drops(Path(sys.argv[1]))
    negative()
    strict_example()
    family()
