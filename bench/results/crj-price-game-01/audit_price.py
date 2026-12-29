"""Check the exact rational bounds using only redacted price receipts."""

from fractions import Fraction as Q
from itertools import combinations
from math import gcd


def need(value, label):
    if not value:
        raise ValueError(label)


def integer(x, lower=1):
    need(type(x) is int and x >= lower, "integer")
    return x


def rational(text):
    need(type(text) is str, "non-string ratio")
    q = Q(text)
    need(str(q) == text and q > 0, "noncanonical ratio")
    return q


def sequence(raw, r):
    need(type(raw) in (tuple, list) and len(raw), "empty sequence")
    pairs = tuple((integer(k), integer(w)) for k, w in raw)
    keys = [k for k, _ in pairs]
    need(keys == sorted(set(keys)) and keys[-1] <= r, "price domain")
    return pairs


def cost(h, k):
    return sum(min(amount, k) * count for amount, count in h)


def mix(h, weights):
    return sum(cost(h, k) * w for k, w in weights)


def decode_work(record):
    r = integer(record["roots"])
    floors, plans, values, seals = {}, set(), {}, {}
    initial = integer(record["initial"])
    integer(record["pages"])
    need(integer(record["extra"], 0) <= 4_000_000 and integer(record["probes"], 0) <= 500_000_000, "budget")
    need(record["model"] == "meeting" or record["probes"] == 0, "unexpected probes")
    extra = 0
    for evidence in record["cuts"]:
        weights = sequence(evidence["weights"], r)
        need(weights not in values and gcd(*(n for _, n in weights)) == 1, "noncanonical objective")
        plan = sequence(evidence["curve"], r)
        seal = evidence["plan"]
        need(
            type(seal) is str and len(seal) == 64 and all(c in "0123456789abcdef" for c in seal), "commitment"
        )
        steps = evidence["steps"]
        need(seals.setdefault(seal, plan) == plan, "one plan has two histograms")
        need(0 < len(steps) <= 96 and steps[0]["extra"] == extra, "inspection history")
        lower = pending = 0
        for i, row in enumerate(steps):
            lower = integer(row["lower"], lower)
            need((integer(row["pending"], 0) == 0) == (i == len(steps) - 1), "unresolved")
            need(type(row["wide"]) is bool, "precision")
            integer(row["vertices"], 2)
            integer(row["arcs"])
            extra = integer(row["extra"], extra + pending)
            pending = row["pending"]
        need(cost(plan, r) <= initial + extra, "longer than all observed positions")
        need(lower == mix(plan, weights), "receipt cost")
        values[weights] = lower
        plans.add(plan)
        if len(weights) == 1:
            floors[weights[0][0]] = lower
    need(extra == record["extra"], "inspection counts")
    need(floors[1] == record["items"] and floors[r] == record["events"], "archived optima")
    for weights, v in values.items():
        need(min(mix(h, weights) for h in plans) == v, "cheaper known plan")
    # Between observed caps the optimum is concave. Slopes cannot increase.
    last = None
    a = c = 0
    for k in sorted(floors):
        slope = Q(floors[k] - c, k - a)
        need(slope >= 0 and (last is None or slope <= last), "inconsistent cap optima")
        a, c, last = k, floors[k], slope
    return floors, plans, values


def verify(record, *, scalar):
    """Dual bound from one weighted cut, upper bound by interpolation."""
    r = record["roots"]
    floors, plans, values = decode_work(record)
    cert = record["endpoints" if scalar else "concave"]
    target = rational(cert["value"])
    need(cert["history"] and cert["history"][-1][-1] == cert["value"], "wrong termination")
    for columns, rows, q in cert["history"]:
        need(integer(columns) <= len(plans) and integer(rows) <= len(floors), "restricted game size")
        rational(q)
    dual = sequence(cert["dual"], r)
    need(target >= 1 and (not scalar or all(k in (1, r) for k, _ in dual)), "price class")
    need(dual in values and all(k in floors for k, _ in dual), "dual requires exact cap optima")
    need(values[dual] == target * sum(w * floors[k] for k, w in dual), "dual gap")
    support = [(sequence(h, r), rational(q)) for h, q in cert["support"]]
    need(len({h for h, p in support}) == len(support) <= len(floors), "duplicate or excessive support")
    need(sum(p for h, p in support) == 1, "normalization")
    need(all(h in plans and p > 0 for h, p in support), "unseen support")
    need(all(mix(h, dual) == values[dual] for h, _ in support), "non-tight support")
    needed = {1, r}
    if not scalar:
        needed.update(k for h, _ in support for k, _ in h)
    for k in needed:
        a = max(t for t in floors if t <= k)
        b = min(t for t in floors if k <= t)
        bound = floors[a] if a == b else Q((b - k) * floors[a] + (k - a) * floors[b], b - a)
        actual = sum(probability * cost(h, k) for h, probability in support)
        need(actual <= target * bound, "lottery exceeds certified cost")
    return target


def axis_check(record):
    """Independent two-coordinate check by enumerating intersections of plan pairs."""
    r = record["roots"]
    floors, plans, _ = decode_work(record)
    pts = {(Q(cost(h, 1), floors[1]), Q(cost(h, r), floors[r])) for h in plans}
    v = min(max(a, b) for a, b in pts)
    for (a, b), (c, d) in combinations(pts, 2):
        if (a - b) * (c - d) < 0:
            p = (d - c) / (a - b + d - c)
            v = min(v, p * a + (1 - p) * c)
    return v
