"""Independent receipt, slot-period, support, all-cap and fair-bit audit."""

import csv
import json
import sys
from collections import Counter
from fractions import Fraction as F
from itertools import accumulate, permutations
from math import gcd, lcm
from pathlib import Path

L, R = map(Path, sys.argv[1:])


def read(p):
    if p.suffix == ".jsonl":
        return list(map(json.loads, p.read_text().splitlines()))
    if p.suffix == ".tsv":
        return list(csv.DictReader(p.read_text().splitlines(), delimiter="\t"))
    return json.loads(p.read_text())


def key(r):
    return (r.get("id", r.get("batch")), r["model"])


def index(p):
    data = read(p)
    idx = {key(row): row for row in data}
    assert len(data) == len(idx)
    return idx


game = index(R / "crj-price-game-01/evidence.jsonl")
faces = index(L / "raw/faces.jsonl")
slots = index(L / "raw/slots.json")
prefix = index(L / "raw/prefix.jsonl")
laws = index(L / "sample/laws.json")
costs = index(L / "sample/costs.tsv")
tickets = index(R / "crj-price-support-01/tickets/uniform.tsv")
budgets = read(L / "sample/budgets.tsv")
assert len(game) == 20 and all(
    game.keys() == other.keys() for other in (faces, slots, laws, costs, tickets)
)
assert len(prefix) == 16 and set(prefix) < set(game)


def paid(h, k):
    return sum(min(x, k) * n for x, n in h)


def curve(h, n):
    # Slope of the piecewise linear capped cost at each integer.
    counts = dict(h)
    active = sum(counts.values())
    z = 0
    out = []
    for i in range(1, n + 1):
        z += active
        out.append(z)
        active -= counts.get(i, 0)
    assert active == 0
    return out


def bins(weights, t):
    n = 1 << t
    d = sum(weights)
    return len({c * n // d for c in accumulate(weights) if (c * n) % d})


def interval(w):
    k = (sum(w) - 1).bit_length()
    return sum(F(bins(w, t), 1 << t) for t in range(k)) + F(2 * bins(w, k), 1 << k)


def rates(w, bits):
    d = sum(w)
    n = 1 << bits
    k = (d - 1).bit_length()
    pending = 0 if not k else F((1 << k) - d, 1 << k) ** (bits // k)
    return pending, F(bins(w, bits), n), F(n - sum(n * x // d for x in w), n)


def signatures(steps, a, point):
    goals = [x - y for x, y in zip(point, a)]
    if not steps:
        result = []
    elif len(steps) == 1:
        (u,) = steps
        result = [F(goals[0], u[0])]
    else:
        u, v = steps
        c = u[0] * v[1] - u[1] * v[0]
        assert c
        result = [
            F(goals[0] * v[1] - goals[1] * v[0], c),
            F(u[0] * goals[1] - u[1] * goals[0], c),
        ]
    for j, needed in enumerate(goals):
        assert sum(d[j] * p for d, p in zip(steps, result)) == needed
    return tuple(result)


def check(ident):
    g, f, s, lottery, stats, u = (
        t[ident] for t in (game, faces, slots, laws, costs, tickets)
    )
    r = g["roots"]
    mu = F(g["concave"]["value"])
    assert r == lottery["roots"] and mu == F(lottery["value"]) == F(
        stats["ideal"]
    ) == F(u["value"])
    rows = g["cuts"]
    floors = {}
    for row in rows:
        w = row["weights"]
        c = sum(amt * paid(row["curve"], k) for k, amt in w)
        assert c == row["steps"][-1]["lower"]
        assert all(
            sum(amt * paid(other["curve"], k) for k, amt in w) >= c for other in rows
        )
        if len(w) == 1:
            assert w[0][1] == 1
            floors[w[0][0]] = c
    assert floors == dict(lottery["optima"]) and {1, r} <= set(floors)
    current = 0
    lower = []
    slope = None
    for b in sorted(floors):
        m = F(floors[b] - floors.get(current, 0), b - current)
        assert m >= 0 and (slope is None or m <= slope)
        lower.extend((floors[b] - (b - j) * m for j in range(current + 1, b + 1)))
        current, slope = b, m
    assert len(lower) == r
    # Dual tightness uses the new paid price and the independently archived minima.
    w = f["prices"]
    target = [mu * floors[k] for k, c in w]
    assert all(c > 0 for k, c in w) and w[-1][0] == r
    assert (
        sum(x * c for x, (_, c) in zip(target, w))
        == f["lower"]
        == f["rounds"][-1]["lower"]
    )
    assert f["initial"] == g["initial"] and f["rounds"][-1]["pending"] == 0
    chain = f["chain"]
    assert sum(c for _, c in chain["changes"]) == chain["projected"]
    nz = [d for d, m in chain["changes"] if any(d) for _ in range(m)]
    assert len(nz) <= 2
    assert all(sum(x * v for x, (k, v) in zip(d, w)) == 0 for d in nz)

    def point(h):
        return tuple(paid(h, k) for k, _ in w)

    a, z = [point(v["curve"]) for v in chain["anchors"]]
    assert all(a[i] + sum(d[i] for d in nz) == z[i] for i in range(len(a)))
    probs = signatures(nz, a, target)
    assert all(0 < x < 1 for x in probs)
    if len(probs) == 2:
        p, q = probs
        assert p > q and p + q != 1
        assert {
            tuple(int((x * (1 << t)) // 1) % 2 for x in (p, q)) for t in range(1, 7)
        } == {(0, 0), (1, 0), (0, 1), (1, 1)}
        known = {
            signatures(nz, a, point(row["curve"]))
            for row in rows
            if sum(amt * paid(row["curve"], k) for k, amt in w) == f["lower"]
        }
        assert known == {(0, 0), (1, 0), (1, 1)}
    required = lcm(*(x.denominator for x in probs))
    nominal = lcm(*(x.denominator for x in target))
    assert (
        required
        == s["lattice"]
        == s["sufficient"]
        == int(stats["slots"])
        == int(u["ticket_witness"])
    )
    assert (
        nominal == s["integer"] == int(u["necessary_multiple"])
        and required % nominal == 0
    )
    full = g["concave"]["support"]
    assert len(full) == len(lottery["support"]) == len(nz) + 1
    assert sum(F(p) for _, p in full) == 1
    masses = []
    curves = []
    weights = []
    for (h, p), law in zip(full, lottery["support"]):
        assert h == law["curve"] and F(p) == F(law["probability"]) > 0
        assert any(row["curve"] == h and row["plan"] == law["plan"] for row in rows)
        assert law["weight"] == F(p) * required
        coords = signatures(nz, a, point(h))
        assert all(x in (0, 1) for x in coords)
        assert all(x >= y for x, y in zip(coords, coords[1:]))
        masses.append((tuple(map(int, coords)), F(p)))
        curves.append(curve(h, r))
        weights.append(law["weight"])
    assert gcd(*weights) == 1 and sum(weights) == required
    assert [v for _, v in sorted(masses)] == [
        x - y for x, y in zip((1, *probs), (*probs, 0))
    ]
    if ident in prefix:
        raw = prefix[ident]
        masks = {candidate["selected"] for candidate in raw["plans"]}
        closure = raw["face"]["closure"]
        assert masks == {
            m
            for m in range(1 << len(closure))
            if all(not (m >> i & 1) or not (c & ~m) for i, c in enumerate(closure))
        }
        points = {point(candidate["curve"]) for candidate in raw["plans"]}
        assert points == {point(h) for h, p in full}
    # Dense all-cap comparisons, ignoring receipt-verifier interpolation shortcuts.
    cols = list(zip(*curves))

    def worst(counts):
        D = sum(counts)
        num, den, at = 0, 1, None
        for k, (row, bound) in enumerate(zip(cols, lower), 1):
            p, q = (
                sum(w * v for w, v in zip(counts, row)) * bound.denominator,
                D * bound.numerator,
            )
            if num * q < den * p or (
                num * q == den * p and at not in floors and k in floors
            ):
                num, den, at = p, q, k
        assert at in floors
        return F(num, den), at

    assert worst(weights)[0] == mu
    assert interval(weights) == F(stats["interval_bits"])
    assert min(map(interval, permutations(weights))) == F(stats["best_interval_bits"])
    k = (required - 1).bit_length()
    assert k == int(stats["width"]) and F(k * (1 << k), required) == F(
        stats["rejection_bits"]
    )
    trial = sum(rates(weights, t)[2] for t in range(96))
    never = 2 if k and required & (required - 1) else 0
    assert trial + F(never, 1 << 96) == F(stats["tree_bits_low"])
    assert trial + F(2 * (len(masses) - 1), 1 << 96) == F(stats["tree_bits_high"])
    bcount = 0
    for row in budgets:
        if key(row) != ident:
            continue
        bits = int(row["budget"])
        assert rates(weights, bits) == tuple(
            F(row[t + "_pending"]) for t in ("rejection", "interval", "tree")
        )
        n = 1 << bits
        for tag in ("floor", "mod"):
            div, rem = divmod(n, required)
            cuts = [0] + [
                (n * c // required if tag == "floor" else div * c + min(c, rem))
                for c in accumulate(weights)
            ]
            counts = [v - u for u, v in zip(cuts, cuts[1:])]
            tv = sum(abs(F(c, n) - F(w, required)) for c, w in zip(counts, weights)) / 2
            assert tv == F(row[tag + "_tv"])
            cost, cap = worst(counts)
            assert (
                cost - mu == F(row[tag + "_excess_low"]) == F(row[tag + "_excess_high"])
            )
            assert (cost > mu) == (required != 1)
            assert cap == int(row[tag + "_witness"])
            bcount += 1
    return {
        "record": ident,
        "paid_component_probabilities": list(map(str, probs)),
        "target_den": nominal,
        "slot_period": required,
        "support": len(full),
        "forced_rules": bcount,
        "all_caps": r,
    }


assert __debug__
assert len({g["demand"] for g in game.values()}) == 9
assert len({(g["trace"], g["model"]) for g in game.values()}) == 18
result = [check(i) for i in sorted(game)]
print(
    json.dumps(
        dict(
            paid_rank_counts=Counter(
                len(w["paid_component_probabilities"]) for w in result
            ),
            coordinates_not_enough=sum(
                w["target_den"] < w["slot_period"] for w in result
            ),
            all_caps=sum(w["all_caps"] for w in result),
            forced_rules=sum(w["forced_rules"] for w in result),
            all_records=result,
        ),
        indent=2,
    )
)
