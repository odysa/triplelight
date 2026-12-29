"""Finite prefix counts and exact work expectations. Nothing here draws random inputs."""

from bisect import bisect_left
from fractions import Fraction as Q
from itertools import accumulate, permutations
from math import gcd

from archive import require


HORIZON = 96
BUDGETS = (8, 16, 32, 64)


def unresolved(weights, bits):
    """Unresolved length-b tapes. Counts are out of all binary words at the same depth."""
    n, d = 1 << bits, sum(weights)
    active = {(n * c) // d for c in list(accumulate(weights))[:-1] if (n * c) % d}
    optimal = n - sum((n * w) // d for w in weights)
    return len(active), optimal


def interval_mean(weights):
    depth = (sum(weights) - 1).bit_length()
    terms = [Q(unresolved(weights, i)[0], 1 << i) for i in range(depth + 1)]
    return sum(terms) + terms[-1]


def updates(weights):
    # The probability that a given boundary still lies strictly inside the current interval.
    d = sum(weights)
    total = Q(0)
    for x in list(accumulate(weights))[:-1]:
        q = d // gcd(x, d)
        total += 2 if q & (q - 1) else 2 - Q(2, q)
    return total


def tree_mean(weights):
    d = sum(weights)
    total = sum(Q(unresolved(weights, t)[1], 1 << t) for t in range(HORIZON))
    if not d & (d - 1):
        require(d <= 1 << HORIZON, "dyadic support beyond audit horizon")
        return total, total
    # Reduced common denominator has an odd factor. At least one pending prefix at every depth.
    n = 1 << HORIZON
    return total + Q(2, n), total + Q(2 * (len(weights) - 1), n)


def rejection_pending(d, bits):
    k = (d - 1).bit_length()
    return Q((1 << k) - d, 1 << k) ** (bits // k) if k else Q(0)


def forced(weights, bits, modulo):
    """Integer frequencies under two deliberately inexact rules over all b-bit words."""
    n, d = 1 << bits, sum(weights)
    q, r = divmod(n, d)
    last = 0
    counts = []
    for c in accumulate(weights):
        end = q * c + min(c, r) if modulo else n * c // d
        counts.append(end - last)
        last = end
    require(last == n, "lost probability mass")
    return counts


def variation(weights, counts):
    d, n = sum(weights), sum(counts)
    return Q(sum(abs(n*w - d*c) for w, c in zip(weights, counts, strict=True)), 2*d*n)


def rows(game):
    """Costs at every supported slope break plus every exactly priced cap."""
    known = dict(game["optima"])
    caps = sorted(known)
    curves = [v["curve"] for v in game["support"]]
    points = sorted(known.keys() | {t for h in curves for t, _ in h})
    table = {t: [] for t in points}
    for curve in curves:
        slope = sum(count for _, count in curve)
        changes = dict(curve)
        prev = work = 0
        for t in points:
            work += slope * (t - prev)
            table[t].append(work)
            prev, slope = t, slope - changes.get(t, 0)
    for t in points:
        if t in known:
            yield t, table[t], Q(known[t]), True
        else:
            i = bisect_left(caps, t)
            a, b = caps[i-1:i+1]
            yield t, table[t], Q((b-t)*known[a] + (t-a)*known[b], b-a), False


def exposure(table, masses):
    """Bracket worst expected cost ratio using known optima and their enclosing chords."""
    d = sum(masses)
    lower = upper = Q(0)
    witness = 0
    for t, costs, bound, exact in table:
        expected = Q(sum(n*c for n, c in zip(masses, costs, strict=True)), d)
        ratio = expected / bound
        upper = max(upper, ratio)
        if exact and ratio > lower:
            lower, witness = ratio, t
    require(upper >= lower > 0, "cost interval")
    return lower, upper, witness


def report(game):
    masses = tuple(x["weight"] for x in game["support"])
    d, m = sum(masses), len(masses)
    k = (d - 1).bit_length()
    table = list(rows(game))
    ideal = Q(game["value"])
    lo, hi, cap = exposure(table, masses)
    require(lo == hi == ideal, "archived expectation differs")
    best, order = min((interval_mean(tuple(masses[i] for i in perm)), perm)
                      for perm in permutations(range(m)))
    tree_lo, tree_hi = tree_mean(masses)
    mean = interval_mean(masses)
    require(tree_lo <= best <= mean <= 3, "entropy cost")
    info = dict(batch=game["batch"], model=game["model"], intervals=m, slots=d,
                cumulative=",".join(map(str, accumulate(masses))), width=k,
                rejection_bits=Q(k * (1 << k), d), interval_bits=mean,
                edge_updates=updates(masses), best_interval_bits=best,
                best_order="".join(map(str, order)), tree_bits_low=tree_lo,
                tree_bits_high=tree_hi, cap_witness=cap, ideal=ideal)
    details = []
    for b in sorted(set(BUDGETS) | {k}):
        edges, leaves = unresolved(masses, b)
        require(leaves <= edges <= m-1, "prefix count")
        row = dict(batch=game["batch"], model=game["model"], budget=b,
                   rejection_pending=rejection_pending(d, b),
                   interval_pending=Q(edges, 1 << b), tree_pending=Q(leaves, 1 << b))
        for method in ("floor", "mod"):
            counts = forced(masses, b, method == "mod")
            low, high, cap = exposure(table, counts)
            require(low >= ideal, "violated archived game")
            row[method + "_tv"] = variation(masses, counts)
            row[method + "_excess_low"] = low - ideal
            row[method + "_excess_high"] = high - ideal
            row[method + "_witness"] = cap
        details.append(row)
    return info, details


def tsv(records):
    keys = tuple(records[0])
    lines = ["\t".join(keys)]
    for row in records:
        require(tuple(row) == keys, "table schema")
        lines.append("\t".join(map(str, row.values())))
    return ("\n".join(lines) + "\n").encode("ascii")


def tables(laws):
    summaries, details = [], []
    for law in laws:
        record, budgets = report(law)
        summaries.append(record)
        details.extend(budgets)
    return {"costs.tsv": tsv(summaries), "budgets.tsv": tsv(details)}
