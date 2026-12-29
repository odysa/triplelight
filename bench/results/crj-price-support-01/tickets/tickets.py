"""Bound the loss from an equal-probability table of M plan choices."""

from bisect import bisect_left
from fractions import Fraction as Q
from itertools import permutations
from math import lcm
from pathlib import Path
import csv
import hashlib
import json
import sys


def require(ok, problem):
    if not ok:
        raise ValueError(problem)


def integer_floor(value, caps, weights, draws):
    """First attainable bound on integral totals at a supporting price."""
    total = value * draws * sum(c * w for c, w in zip(caps, weights, strict=True))
    require(total.denominator == 1, "non-integral price")
    bounds = [int(value * draws * c) for c in caps]
    short = total - sum(w * x for w, x in zip(weights, bounds, strict=True))
    last = value
    while short > 0:
        last, i = min((Q(x + 1, draws * c), i) for i, (x, c) in
                      enumerate(zip(bounds, caps, strict=True)))
        bounds[i] += 1
        short -= weights[i]
    return last


def chord(floors, k):
    """Integer cap minima dominate the chord of their known values."""
    if k in floors:
        return floors[k]
    keys = sorted(floors)
    i = bisect_left(keys, k)
    require(0 < i < len(keys), "uncertified outer price")
    lo, hi = keys[i-1], keys[i]
    return ((hi - k) * floors[lo] + (k - lo) * floors[hi] + hi - lo - 1) // (hi - lo)


def compositions(n, d):
    if d == 1:
        yield (n,)
    else:
        for part in range(n + 1):
            for rest in compositions(n - part, d - 1):
                yield (part, *rest)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def table_value(draws, amounts, knots):
    """Upper estimate and critical cap for one table. First critical cap wins."""
    high, scale, cap = -1, 1, 0
    for k, row, floor in knots:
        v = dot(row, amounts)
        if v * scale > high * floor:
            high, scale, cap = v, floor, k
    return Q(high, scale * draws), cap


def quantize(prob, draws, order):
    last, total = 0, Q()
    result = [0] * len(order)
    for i in order:
        total += draws * prob[i]
        end = int(total + Q(1, 2))
        result[i] = end - last
        last = end
    require(last == draws, "incomplete draw table")
    return tuple(result)


def volume(order, knots):
    """A cap-uniform upper bound on half the ordered cost variation."""
    def variation(row):
        return sum(abs(row[i] - row[j]) for i, j in zip(order, order[1:]))
    return max(Q(variation(row), 2 * b) for _, row, b in knots)


def search(draws, prices, knots, first):
    """Exact search on the supplied histograms only, with rigorous pruning."""
    incumbent, cap = table_value(draws, first, knots)
    winner = first
    for counts in compositions(draws, len(first)):
        if any(dot(row, counts) * incumbent.denominator >=
               incumbent.numerator * b * draws for _, row, b in prices):
            continue
        candidate, at = table_value(draws, counts, knots)
        if candidate < incumbent:
            incumbent, cap, winner = candidate, at, counts
    return incumbent, cap, winner


def staircase(record, budgets):
    from audit_price import cost, decode_work, verify

    value = verify(record, scalar=False)
    bounds, _, _ = decode_work(record)
    report = record["concave"]
    hist, raw = zip(*report["support"], strict=True)
    require(len(raw) <= 3, "this enumeration is for the three-plan study")
    probabilities = list(map(Q, raw))
    axes, weights = zip(*report["dual"], strict=True)
    minima = [bounds[k] for k in axes]
    denominator = lcm(*[(value * b).denominator for b in minima])
    witness = lcm(*(q.denominator for q in probabilities))
    require(not witness % denominator, "inconsistent denominator")

    points = sorted(set(bounds).union(m for h in hist for m, _ in h))
    knots = [(k, tuple(cost(h, k) for h in hist), chord(bounds, k)) for k in points]
    prices = [p for p in knots if p[0] in axes]
    evaluated = [p for p in knots if p[0] in bounds]
    mass = tuple(int(q * witness) for q in probabilities)
    require(table_value(witness, mass, knots)[0] == value, "certificate cost")
    key = record["id"], record["model"]
    half, order = min((volume(o, knots), o) for o in permutations(range(len(hist))))
    notes = [*key, value, denominator, witness, half, ",".join(str(i + 1) for i in order)]
    rows = []
    for m in budgets:
        lower = integer_floor(value, minima, weights, m)
        proposal = quantize(probabilities, m, order)
        rounded, _ = table_value(m, proposal, knots)
        require(lower <= rounded <= value + half / m, "rounding bound")
        upper, k, counts = search(m, prices, knots, proposal)
        restricted, _, _ = search(m, prices, evaluated, counts)
        require(lower <= restricted <= upper <= rounded, "inconsistent bracket")
        require((lower == value) == (m % denominator == 0), "tight price arithmetic")
        rows.append([*key, m, lower, restricted, upper, rounded, k, int(k in bounds),
                     ",".join(map(str, counts)), f"{float(upper - value):.12f}"])
    return notes, rows


def load(game):
    sys.path.insert(0, str(game.resolve()))
    data = (game / "evidence.jsonl").read_bytes()
    require(hashlib.sha256(data).hexdigest() ==
            "10ed16543bcfc4da6a8797ca79770968aae9a30e62645fbaa2122751d1184eab", "ledger")
    return list(map(json.loads, data.splitlines()))


def write_report(stream, records, budgets, summary=False):
    output = csv.writer(stream, delimiter="\t", lineterminator="\n")
    fields = ("batch model value necessary_multiple ticket_witness variation_half order" if summary else
              "batch model M integer_floor restricted_lower witness_upper rounded_upper cap known allocation excess")
    output.writerow(fields.split())
    for record in records:
        row, detail = staircase(record, () if summary else budgets)
        output.writerows([row] if summary else detail)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--summary"]):
        raise SystemExit("usage: tickets.py GAME_DIRECTORY [--summary]")
    write_report(sys.stdout, load(Path(sys.argv[1])), tuple(1 << j for j in range(9)),
                 bool(sys.argv[2:]))
