"""Match the two independent-branch counts using only earlier subject scans."""

import argparse
from fractions import Fraction
from pathlib import Path

from . import coefficients, frontier
from ..wildcard import model, review
from audit_pack import require
from factor_diagnostic import encoded, write
from factor_scope import parse
from prepare import digest


def signature(query, shape):
    """Restrict to one fresh mandatory spoke and unrelated outgoing private leaves."""
    if len(shape.mandatory) != 1 or not model.variable(shape.mandatory[0][2]):
        return None
    branch_ids = []
    _, arms = parse(query)
    for (root, p, child), tail in shape.chains:
        if len(tail) != 1:
            return None
        q, = tail
        if not any(s == child and predicate == q and model.variable(o)
                   for ((s, predicate, o),), _ in arms):
            return None
        branch_ids.append(p)
    suffixes = {q for _, (q,) in shape.chains}
    if len(suffixes) != 1:
        return None
    continuation, = suffixes
    common = tuple(p for _, p, _ in (*shape.mandatory, *shape.private))
    roles = (*common, *branch_ids, continuation)
    if len(set(roles)) != len(roles):
        return None
    return common, tuple(branch_ids), continuation


def pair(checkout, private):
    signed, values = review.load(checkout, private)
    sizes = coefficients.totals(checkout, private, signed)
    members = [(q.key, signature(q.query, shape)) for q, shape in model.cases(checkout)
               if shape and len(shape.chains) >= 2]
    require(len(members) == 2 and all(row[1] is not None for row in members), "unmatched shapes")
    first, second = sorted(members, key=lambda row: len(row[1][1]))
    old, (base, prefix, predicate) = first
    new, (core, longer, other) = second
    require(base == core and prefix == longer[:-1] and predicate == other, "the roots or roles differ")
    require(len(sizes[old]) == len(prefix) and len(sizes[new]) == len(longer), "different arity")
    tails = set(sizes[old] + sizes[new])
    require(len(tails) == 1, "different tail totals")
    return (old, new), predicate, signed, values, tails.pop()


def observe(profile):
    bounds = profile.bounds()
    vertices = bounds.pop("vertices")
    short, long = bounds["short"], bounds["long"]
    rectangle = [] if not short[0] else [str(Fraction(long[0], short[1])), str(Fraction(long[1], short[0]))]
    return dict(**bounds, rectangle=rectangle, corners=len(vertices), hull=digest(encoded(vertices)))


def report(checkout, private):
    keys, _, signed, values, population = pair(checkout, private)
    records = [values[k] for k in keys]
    masks = tuple(tuple(r["cells"]) for r in records)
    profile = frontier.Profile(*masks, population, int(population > 0))
    prior = [[r["lower"], r["upper"]] for r in records]
    result = observe(profile)
    for name, (low, high) in zip(("short", "long"), prior, strict=True):
        require(result[name][0] == low and result[name][1] <= high, "envelope should only tighten")
    ratio = [str(Fraction(prior[1][0], prior[0][1])), str(Fraction(prior[1][1], prior[0][0]))]
    return dict(subject=signed["raw"], assignment=digest(encoded(keys)), masses=digest(encoded(masks)),
                older=prior, independent=ratio, shared=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("checkout", "private", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    write(args.output, report(args.checkout, args.private))
