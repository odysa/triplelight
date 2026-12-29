"""Check minimum equal-slot denominators for the preserved dual faces."""
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from math import gcd, lcm
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1] / "crj-price-game-01"
sys.path.insert(0, str(GAME))
from audit_price import cost, decode_work, mix, rational, sequence, verify
sys.path.insert(0, str(HERE))
from residual import expect
from moves import add, vector



def min_slots(columns, target):
    """Order of target minus a reference point in the difference lattice.

    All columns have one common, strictly positive integer supporting price.
    At most three coordinates occur here. Deleting the final coordinate is
    injective on the hyperplane of differences.
    """
    q = lcm(*(v.denominator for v in target))
    anchor = columns[0]
    def scale(x, factor):
        return tuple(int(factor * (a - b)) for a, b in zip(x, anchor, strict=True))[:-1]
    diffs = [scale(c, 1) for c in columns[1:]]
    goal = scale(target, q)
    expect(len(target) <= 3, "larger minors required")
    if len(goal) == 2:
        def area(x, y):
            return x[0] * y[1] - x[1] * y[0]
        index = gcd(*(area(x, y) for x, y in combinations(diffs, 2)))
        if index:
            augmented = gcd(index, *(area(x, goal) for x in diffs))
            return q, q * (index // augmented)
        expect(all(area(x, goal) == 0 for x in diffs), "target outside column span")
    for j, value in enumerate(goal):
        step = gcd(*(x[j] for x in diffs))
        if step:
            return q, q * (step // gcd(step, value))
        expect(value == 0, "target outside scalar span")
    return q, q


def enumerate_masks(desc):
    """Check every closed subset of a small projected order by enumeration."""
    n = len(desc["group_sizes"])
    expect(n < 20, "saved order exceeds independent enumeration limit")
    full = (1 << n) - 1
    reach = desc["closure"]
    expect(len(reach) == n and all(s >= 1 for s in desc["group_sizes"]), "bad classes")
    for i, mask in enumerate(reach):
        expect(0 <= mask <= full and mask >> i & 1, "not reflexive")
        for j, forces in enumerate(reach):
            if j != i and mask >> j & 1:
                expect(not (forces >> i & 1), "indistinguishable components")
                expect(not forces & ~mask, "not transitive")
    return {mask for mask in range(full + 1)
            if all(not (mask >> i & 1) or not (a & ~mask)
                   for i, a in enumerate(reach))}


def inspect(receipt, game, prefix):
    value = verify(game, scalar=False)
    r = game["roots"]
    floors, _, _ = decode_work(game)
    prices = sequence(receipt["prices"], r)
    recorded = sequence(game["concave"]["dual"], r)
    expected = ((1, 1), (r, 1)) if value == 1 and recorded[-1][0] < r else recorded
    expect(prices == expected and prices[-1][0] == r, "supporting price")
    target = tuple(value * floors[k] for k, _ in prices)
    dual = sum(w * c for (_, w), c in zip(prices, target, strict=True))
    expect(dual == receipt["lower"], "not tight")
    history = receipt["rounds"]
    expect(1 <= len(history) <= 96, "bad round count")
    paid = floor = 0
    for i, step in enumerate(history):
        expect(step["extra"] >= paid and (not i or step["extra"] > paid), "inspection history")
        expect(floor <= step["lower"] <= dual, "nonmonotone bound")
        expect((step["pending"] > 0) == (i + 1 < len(history)), "unsettled frontier")
        paid = step["extra"]
        floor = step["lower"]
    expect(floor == dual, "rounds did not close")
    stats = receipt["chain"]
    n = stats["projected"]
    expect(0 <= n <= stats["free"] and
           n + stats["forced_source"] + stats["forced_sink"] <= stats["nodes"], "incorrect SCC roster")
    counts = [(tuple(x), count) for x, count in stats["changes"]]
    expect(sum(c for _, c in counts) == n and all(c > 0 for _, c in counts), "wrong total")
    steps = [x for x, _ in counts if any(x)]
    active = sum(c for x, c in counts if any(x))
    endpoints = [sequence(a["curve"], r) for a in stats["anchors"]]
    expect(len(endpoints) == 2 and all(mix(h, prices) == dual for h in endpoints), "invalid extremes")
    base, last = (vector(cost, prices, h) for h in endpoints)
    running = base
    for x, c in counts:
        expect(sum(z*w for z, (_, w) in zip(x, prices, strict=True)) == 0, "price change")
        running = add(running, tuple(c*t for t in x))
    expect(running == last, "bad chain sum")
    columns = [base, *(add(base, x) for x in steps)]
    q, necessary = min_slots(columns, target)
    support = [(sequence(h, r), rational(p)) for h, p in game["concave"]["support"]]
    for (k, _), t in zip(prices, target, strict=True):
        expect(sum(cost(h, k) * p for h, p in support) == t, "witness not tight")
    witness = lcm(*(p.denominator for _, p in support))
    expect(witness % necessary == 0 and necessary % q == 0, "invalid lattice bound")
    # All observed games have at most two individually effective SCCs.
    # A subset sum is necessary here. Some subsets may be infeasible.
    expect(active <= 2 and len(steps) == active, "unanticipated active multiplicity")
    potential = {base}
    for x in steps:
        potential |= {add(v, x) for v in potential}
    expect(all(vector(cost, prices, h) in potential for h, _ in support), "absent support")
    prior = None
    if prefix is not None:
        for k in ("id", "model", "prices", "lower", "initial", "probes", "rounds"):
            expect(receipt[k] == prefix[k], "different refinement")
        records = prefix["plans"]
        expect(len({a["plan"] for a in records}) == len(records), "duplicate projected plan")
        masks = enumerate_masks(prefix["face"])
        expect({a["selected"] for a in records} == masks and len(masks) == len(records), "missing mask")
        expect(len(prefix["face"]["closure"]) == n, "different component count")
        lo, hi = min(masks), max(masks)
        for x, tag in zip(stats["anchors"], (lo, hi), strict=True):
            expect(dict(x, selected=tag) in records, "different extreme")
        curves = {sequence(rec["curve"], r) for rec in records}
        expect(all(mix(c, prices) == dual for c in curves), "different price")
        expect({vector(cost, prices, h) for h in curves} == potential, "different image")
        expect(min_slots(sorted(potential), target) == (q, necessary), "different period")
        prior = len(records)

    return dict(batch=game["id"], model=game["model"], rounds=len(history), extra=paid,
                projected=n, effective=active, enumerated=prior, integer=q, lattice=necessary,
                sufficient=witness, closed=necessary == witness)


def summarize(ledger, rows, prefixes):
    key = lambda row: (row["id"], row["model"])
    games = {key(g): g for g in ledger}
    expect(len(games) == len(ledger), "duplicate game")
    expect(sorted(map(key, rows)) == sorted(games), "wrong roster")
    short = {key(x): x for x in prefixes}
    expect(sorted(short) == sorted(games)[:16] and len(prefixes) == 16, "different early attempts")
    return [inspect(row, games[key(row)], short.get(key(row))) for row in sorted(rows, key=key)]


RECEIPT = "3035225988bac7bbfb46fe0826a993853ebcc71df07851b95ab68f885f1a6beb"
EARLY = "1ad0ebed5d650bb2cd0341eafafd4927576429e15b2d29ef294b1f4b259392d7"



def main():
    path = GAME / "evidence.jsonl"
    raw = path.read_bytes()
    expect(sha256(raw).hexdigest() == "10ed16543bcfc4da6a8797ca79770968aae9a30e62645fbaa2122751d1184eab",
           "different demand ledger")
    data = (HERE / "faces.jsonl").read_bytes()
    expect(sha256(data).hexdigest() == RECEIPT, "changed projection")
    prefix = (HERE / "prefix.jsonl").read_bytes()
    expect(sha256(prefix).hexdigest() == EARLY, "different primary prefix")
    report = summarize(list(map(json.loads, raw.splitlines())), list(map(json.loads, data.splitlines())),
                       list(map(json.loads, prefix.splitlines())))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
