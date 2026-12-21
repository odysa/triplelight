"""Sign costs with one in-place verdict word per complete group of 32 labels."""
from fractions import Fraction
import json

from .sign_prefix import Plan, compositions


def choose(cost, counts, n, positives):
    masses = (n-positives, positives)
    keys = tuple(3*x+c if cost else x for x, c in zip(masses, counts, strict=True))
    return keys[1] > keys[0]


def witness(counts, n, lower, pending):
    """Return the common optimal side over every remaining feasible positive mass."""
    lo = lower[1] if pending[0] else n-lower[0]
    hi = n-lower[0] if pending[1] else lower[1]
    if lo > hi:
        raise AssertionError("impossible unresolved mass")
    possible = range(lo, hi+1) if hi-lo <= 128 else (lo, hi)
    options = {choose(True, counts, n, p) for p in possible}
    return options.pop() if len(options) == 1 else None


def estimate(weights, rule):
    if rule not in ("anchored", "priced", "certified"):
        raise ValueError("unknown anchor rule")
    n, d = sum(map(abs, weights)), len(weights)
    c, w = (n+31)//32, d//32
    counts = [0, 0]
    lower = [0, 0]
    unknown = [[], []]
    for i, weight in enumerate(weights):
        if type(weight) is not int or weight == 0:
            raise ValueError("invalid occurrence count")
        side = int(weight > 0)
        counts[side] += 1
        if i % 32 == 31:
            lower[side] += abs(weight)
        else:
            lower[side] += 1
            unknown[side].append(i)
    pending = list(map(len, unknown))
    side = int(pending[1] <= pending[0])
    reads = blocks = 0
    complete = rule != "certified"
    certificate = None if complete else witness(counts, n, lower, pending)
    if certificate is None:
        for i in unknown[side]:
            reads += 1
            pending[side] -= 1
            lower[side] += abs(weights[i])-1
            if not complete:
                certificate = witness(counts, n, lower, pending)
                if certificate is not None:
                    blocks = min(w, i//32+1)
                    break
        if complete:
            blocks = w
        if not pending[side]:
            lower[1-side] = n-lower[side]
    elif not pending[side]:
        lower[1-side] = n-lower[side]
    positive = sum(a for a in weights if a > 0)
    flip = choose(rule != "anchored", counts, n, positive)
    if not complete and certificate != flip:
        raise AssertionError("certificate disagrees with complete masses")
    masses = n-positive, positive
    cost = [j+3*m for j, m in zip(counts, masses, strict=True)]
    oracle = d+2*c+min(cost)
    total = d+2*c+cost[int(not flip)] + 3*w + blocks + reads
    if (2*reads > d-w or blocks > w
            or rule != "anchored" and 64*total > 77*oracle):
        raise AssertionError("claimed operand bound does not hold")
    if rule == "certified" and 1153*total > 1387*oracle:
        raise AssertionError("sharpened bound does not hold")
    plan = Plan(d, *lower, flip, masses[int(not flip)])
    j = counts[int(not flip)]
    return plan, dict(indexed_labels=d, selected_labels=j, marked_labels=j, marked_rows=plan.marks,
                      weight_reads=reads, weight_chunks=blocks, index_words=w, oracle=oracle, total=total)


def family(m, certified):
    # Every overwritten label is negative. The remaining signs split evenly.
    a = ([1]*30 + [-1]*32 + [1, -1])*m
    if certified:
        a[32] = -(8*m//3+2)
    return a


def audit(limit=10):
    checked = reduced = price_switch = explicit = 0
    for n in range(1, limit+1):
        for a in compositions(n):
            minority, base = estimate(a, "anchored")
            priced, full = estimate(a, "priced")
            guarded, partial = estimate(a, "certified")
            checked += 1
            price_switch += minority.complement != priced.complement
            reduced += partial["total"] < full["total"]
            if (full["total"] > base["total"] or partial["total"] > full["total"]
                    or priced.complement != guarded.complement):
                raise AssertionError("unexpected dominance failure")
    samples = []
    for m in (1, 2, 3, 7, 8, 16, 64, 500):
        for guarded, rule in enumerate(("priced", "certified")):
            a = family(m, guarded)
            _, score = estimate(a, rule)
            ratio = Fraction(score["total"], score["oracle"])
            if (not guarded and ratio != Fraction(77, 64)
                    or guarded and ratio > Fraction(1387, 1153)):
                raise AssertionError("family does not reproduce claimed ratio")
            samples.append(dict(rule=rule, labels=len(a), n=sum(map(abs, a)), ratio=str(ratio), **score))
    # Vary both signs and the position of one excess mass across chunk boundaries.
    for d in (31, 32, 33, 63, 64, 65, 95, 96, 97):
        for width in (1, 2, 5, 32):
            for i in range(d):
                a = [(-1 if j//width % 2 else 1)*(1+int(j == i)*d) for j in range(d)]
                for rule in ("anchored", "priced", "certified"):
                    estimate(a, rule)
                    explicit += 1
    return dict(rows_through=limit, compositions=checked, price_switches=price_switch,
                less_work=reduced, boundary_checks=explicit, witnesses=samples)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
