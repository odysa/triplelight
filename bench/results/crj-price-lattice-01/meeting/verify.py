"""Cross-check the paid projections, exact fresh-bit bounds and interval witnesses."""

import csv
import json
import sys
from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
from itertools import accumulate, permutations, product
from math import gcd, isqrt, lcm
from pathlib import Path


def check(condition, label):
    if not condition:
        raise ValueError(label)


def load(lattice, game):
    roots = {"crj-price-lattice-01": lattice, "crj-price-game-01": game}
    files = {}
    for line in Path(__file__).with_name("SOURCES").read_text().splitlines():
        digest, name = line.split()
        package, relative = name.split("/", 1)
        data = (roots[package] / relative).read_bytes()
        check(sha256(data).hexdigest() == digest, name)
        files[relative] = data.decode()
    return (
        [json.loads(s) for s in files["evidence.jsonl"].splitlines()],
        [json.loads(s) for s in files["raw/faces.jsonl"].splitlines()],
        json.loads(files["sample/laws.json"]),
        list(csv.DictReader(files["sample/costs.tsv"].splitlines(), delimiter="\t")),
    )


def dot(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True))


def cap(curve, k):
    return sum(min(k, m) * n for m, n in curve)


def denominator(p):
    return lcm(*(x.denominator for x in p))


def nondyadic(x):
    return x.denominator & (x.denominator - 1) != 0


def check_caps(law):
    """Test every integer cap using chords between archived single-cap optima."""
    total = Counter()
    for item in law["support"]:
        for m, n in item["curve"]:
            total[m] += n * item["weight"]
    active = sum(total.values())
    spent = 0
    mu = Q(law["value"])
    samples = law["optima"]
    check(samples[0][0] == 1 and samples[-1][0] == law["roots"], "optimum endpoints")
    j = 0
    tight = []
    for k in range(1, law["roots"] + 1):
        if k > samples[j + 1][0]:
            j += 1
        (a, x), (b, y) = samples[j:j + 2]
        check(a <= k <= b and a < b, "bracket")
        spent += active
        active -= total[k]
        slack = (mu.numerator * law["denominator"] * ((b - k) * x + (k - a) * y)
                 - mu.denominator * (b - a) * spent)
        check(slack >= 0, ("upper bound", k))
        if slack == 0:
            tight.append(k)
    check(active == 0, "multiplicities")
    return tight


def validate(game, face, law, cost):
    key = game["id"], game["model"]
    check(key == (face["id"], face["model"]) == (law["batch"], law["model"])
          == (cost["batch"], cost["model"]), "record keys")
    check(game["roots"] == law["roots"], "root count")
    single = {}
    for cut in game["cuts"]:
        step = cut["steps"][-1]
        price = sum(w * cap(cut["curve"], k) for k, w in cut["weights"])
        check(step["pending"] == 0 and price == step["lower"], "weighted cut")
        if len(cut["weights"]) == 1:
            (k, w), = cut["weights"]
            check(w > 0 and price % w == 0, "single price")
            single[k] = price // w
    check(sorted(single.items()) == list(map(tuple, law["optima"])), "sampled floors")
    support = law["support"]
    check([[a["curve"], a["probability"]] for a in support] == game["concave"]["support"],
          "support order")
    check(all(any(a["plan"] == c["plan"] and a["curve"] == c["curve"] for c in game["cuts"])
              for a in support), "support witnesses")
    p = tuple(Q(a["probability"]) for a in support)
    check(sum(p) == 1 and min(p) > 0 and denominator(p) == law["denominator"]
          and all(x * law["denominator"] == a["weight"] for a, x in zip(support, p, strict=True)),
          "probabilities")
    check(law["value"] == game["concave"]["value"] == cost["ideal"], "game value")
    paid, price = zip(*face["prices"])
    check(min(price) > 0 and paid[-1] == law["roots"], "positive delivery price")
    floor = tuple(single[k] for k in paid)
    mu = Q(law["value"])
    step = face["rounds"][-1]
    check(step["pending"] == 0 and step["lower"] == face["lower"] == mu * dot(price, floor),
          "supporting lower bound")
    check(set(paid) <= set(check_caps(law)), "paid targets")

    def project(record):
        return tuple(cap(record["curve"], k) for k in paid)

    chain = face["chain"]
    a, top = map(project, chain["anchors"])
    check(sum(n for _, n in chain["changes"]) == chain["projected"], "component counts")
    moves = [tuple(m) for m, n in chain["changes"] if any(m) for _ in range(n)]
    check(len(moves) <= 2 and all(dot(m, price) == 0 for m in moves)
          and dot(a, price) == face["lower"], "price invariance")
    if len(moves) == 2:
        x, y = moves
        check(x[0] * y[1] != x[1] * y[0], "independent changes")
    corners = {}
    for z in product((0, 1), repeat=len(moves)):
        v = tuple(a[j] + dot(z, [m[j] for m in moves]) for j in range(len(a)))
        corners[v] = "".join(map(str, z))
    check(len(corners) == 2 ** len(moves) and corners[top] == "1" * len(moves), "cube")
    observed = [project(record) for record in support]
    check(len(set(observed)) == len(observed) == len(moves) + 1
          and set(observed) <= corners.keys(), "observed corners")
    check(tuple(dot(p, row) for row in zip(*observed)) == tuple(mu * v for v in floor),
          "projected mean")
    extra = []
    for point, signature in corners.items():
        charges = dict(zip(paid, point, strict=True))
        excluded = []
        for j, cut in enumerate(game["cuts"]):
            if all(k in charges for k, _ in cut["weights"]):
                gap = cut["steps"][-1]["lower"] - sum(w * charges[k] for k, w in cut["weights"])
                if gap > 0:
                    excluded.append([j, gap])
        if point in observed:
            check(not excluded, "contradictory cuts")
        else:
            extra.append((signature, point, excluded))
    if len(moves) < 2:
        check(not extra, "all projected points observed")
        if moves:
            check(all(map(nondyadic, p)), "binary probabilities")
        return len(moves), None
    return len(moves), (a, moves, observed, p, extra)


def pending(p, t):
    r = 1 << t
    return r - sum(r * q.numerator // q.denominator for q in p)


def interval(p):
    """At each depth count distinct bins with a strictly interior boundary."""
    check(min(p) > 0 and sum(p) == 1, "interval law")
    boundaries = list(accumulate(p))[:-1]
    prefix = []
    t = 0
    while True:
        r = 1 << t
        points = [r * q for q in boundaries]
        counts = len({x.numerator // x.denominator for x in points if x.denominator != 1})
        if counts == sum(map(nondyadic, boundaries)) and all(
                x.denominator == 1 or nondyadic(x) for x in points):
            # Dyadic boundaries have aligned and the remaining bins stay separate.
            value = sum(Q(n, 1 << i) for i, n in enumerate(prefix)) + Q(2 * counts, r)
            return value, prefix, counts
        prefix.append(counts)
        t += 1


def no_carry_test(law):
    """Rule out every proper split of a signature on the minimum slot grid."""
    d = law["denominator"]
    prime = d // 119
    check(prime * 119 == d and prime == 509913301 and pow(2, 24, 119) == 1, "period factors")
    order = prime - 1
    check(all(prime % j for j in range(2, isqrt(prime) + 1)), "prime")
    for n in (2, 3, 5, 13, 17, 7691):
        check(all(n % j for j in range(2, isqrt(n) + 1)), "prime factor")
        check(pow(2, order // n, prime) != 1, "order witness")
    check(order == 4 * 3 * 25 * 13 * 17 * 7691 and gcd(order, 24) == 12, "factorization")
    proof = []
    for row, (small, shift) in zip(law["support"], [(11, 20), (119, 5), (97, 21)], strict=True):
        n = row["weight"]
        shifted = n << shift
        check(shifted % 119 == small % 119 and shifted % prime != 0, "residue mod 119")
        check(pow(shifted, order // 12, prime) == pow(small, order // 12, prime),
              "same orbit mod prime")
        # After rotating the parent to small, its proper subcounts lie in [1, small).
        last = 0
        for part in range(1, small):
            witness = next((t for t in range(43) if (part << t) % d > (small << t) % d), None)
            check(witness is not None, "proper split survives")
            last = max(last, witness)
        proof.append(dict(weight=n, small=small, shift=shift, max_witness=last))
    return proof


def interval_grid(p):
    """Lower bounds on interior mass for laws with limited powers of two in their grids."""
    gaps = []
    for h in (6, 7):
        unit = 1 << h
        gaps.append(min(q - Q(q * unit // 1, unit) for q in p))
    check(gaps[0] > Q(1, 128) and gaps[1] > Q(1, 2048), "interior interval mass")
    return list(map(str, gaps))


def meeting(game, face, law, cost, data):
    a, moves, observed, p, extra = data
    x, y = moves
    d = denominator(p)
    check(d == 60679682819 and d % 2 == 1 and all(map(nondyadic, p))
          and min(p) > Q(1, 128) and max(p) < Q(1, 2), "meeting masses")
    check(extra[0][0] == "01" and len(extra) == 1 and [22, 5327] in extra[0][2],
          "missing signature")
    cut = game["cuts"][22]
    axes, g = zip(*cut["weights"])
    check(axes == tuple(k for k, _ in face["prices"]) and dot(g, x) == -dot(g, y) == 5327
          and dot(g, a) == cut["steps"][-1]["lower"], "exclusion certificate")

    levels = [pending(p, t) for t in range(96)]
    period = 1_019_826_600
    check(pow(2, period, d) == 1 and levels[:12] == [1] + [2] * 6 + [1] * 5, "tree counts")
    partial = sum(Q(n, 1 << t) for t, n in enumerate(levels))
    lo, hi = (partial + Q(c, 1 << 96) for c in (2, 4))
    check((lo, hi) == (Q(cost["tree_bits_low"]), Q(cost["tree_bits_high"])), "tree bounds")
    scale = 10 ** 25
    check(lo * scale // 1 == hi * scale // 1, "decimal enclosure")
    check({interval(order)[0] for order in permutations(p)} == {Q(cost["interval_bits"])} == {3},
          "three intervals")

    anchor = face["chain"]["anchors"][1]
    plans = [row["plan"] for row in law["support"]]
    check(anchor["plan"] not in plans and anchor["curve"] == law["support"][1]["curve"],
          "fourth plan")
    costs = {}
    for i, j, k in permutations(range(3)):
        q = Q(p[i] * 128 // 1, 128)
        four = q, p[j], p[i] - q, p[k]
        check([pending(four, t) for t in range(96)] == levels, "split floors")
        value, first, tail = interval(four)
        costs["".join(map(str, (i, j, k)))] = str(value)
        if (i, j, k) == (1, 0, 2):
            witness = dict(probabilities=list(map(str, four)),
                           plans=[anchor["plan"], *plans], denominator=denominator(four),
                           mean=str(value), intervals_at_depth=first, intervals_thereafter=tail)
            check(q == Q(11, 128) and denominator(four) == 128 * d and value == Q(3057, 1024)
                  and first == [1] + [2] * 6 + [1] * 4 and tail == 2, "four intervals")
    check(hi < min(map(Q, costs.values())) == Q(witness["mean"]) < 3 - Q(1, 128),
          "interval comparison")
    return dict(caps=axes, price=face["prices"], projected=observed, increments=moves,
                determinant=x[0] * y[1] - x[1] * y[0], denominator=d,
                weights=[item["weight"] for item in law["support"]], excluded=extra,
                cut22=dict(weights=g, lower=dot(g, a)), period=period, first_12=levels[:12],
                bounds=[str(lo), str(hi)], floor_scaled_10_25=int(lo * scale),
                four_interval_candidates=costs, four_interval_witness=witness,
                rotations=no_carry_test(law), min_grid_gaps=interval_grid(p))


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: verify.py LATTICE_DIR GAME_DIR")
    records = load(*map(Path, sys.argv[1:]))
    counts = Counter()
    report = {}
    for game, face, law, cost in zip(*records, strict=True):
        dim, data = validate(game, face, law, cost)
        counts[dim] += 1
        if dim == 2:
            check(game["id"] == "c2rpqs/143", "rank two")
            if game["model"] == "meeting":
                report["meeting"] = meeting(game, face, law, cost, data)
            else:
                check(game["model"] == "paired" and data[-1] == [("01", (44123, 56148, 475448), [])],
                      "paired inconclusive")
                report["paired_unexcluded"] = data[-1][0][1]
    check(counts == {0: 2, 1: 16, 2: 2}, "record counts")
    report["cap_positions"] = sum(law["roots"] for law in records[2])
    report["records_by_rank"] = dict(counts)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
