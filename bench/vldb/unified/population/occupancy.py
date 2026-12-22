"""Bound reconstruction information at fixed per-predicate support sizes."""

import argparse
from functools import lru_cache
import json
import math
from pathlib import Path

if __package__:
    from . import population
    from .log_count import (
        Log,
        ZERO,
        SCALE,
        ceildiv,
        choose,
        coverage_capacity,
        factorial,
        ln,
        occupied,
        onto,
    )
else:
    import population
    from log_count import (
        Log,
        ZERO,
        SCALE,
        ceildiv,
        choose,
        coverage_capacity,
        factorial,
        ln,
        occupied,
        onto,
    )


def _screened(a, b, n):
    # Hit all rows first. A random row samples without replacement, so
    # coverage on the other side dominates n independent draws.
    one = occupied(a, b, n)
    lower = one + onto(n, b) - ln(b).times(n)
    # All-retentions refinement in marked.md. Taking the orientation
    # with more rows and the unrestricted-column cap loses <1 nat.
    retention = ceildiv(
        (b - 1) * (2 * a * b + 4 * a + 5 * n - 8) * SCALE, 4 * a * a * b
    )
    return Log(lower.lo, min(one.hi, lower.hi + retention))


@lru_cache(maxsize=8192)
def incidence(a, b, n):
    """Nonempty rows and columns on known, labelled supports."""
    if not max(a, b) <= n <= min(a * b, 2**32) or min(a, b) < 1:
        raise ValueError("infeasible binary relation")
    if n == a * b:
        return ZERO
    if n == max(a, b):
        return onto(n, min(a, b))
    if n <= 24:
        return ln(
            sum(
                (-1) ** (i + j)
                * math.comb(a, i)
                * math.comb(b, j)
                * math.comb((a - i) * (b - j), n)
                for i in range(a + 1)
                for j in range(b + 1)
            )
        )
    left, right = _screened(a, b, n), _screened(b, a, n)
    paired = onto(n, a) + onto(n, b) - factorial(n)
    return Log(
        max(0, left.lo, right.lo),
        min(left.hi, right.hi, paired.hi, choose(a * b, n).hi),
    )


def supports(u, sizes):
    """Sets of given sizes whose union is the labelled universe."""
    n = sum(sizes)
    if not sizes or min(sizes) < 1 or not max(sizes) <= u <= n:
        raise ValueError("infeasible role dictionary")
    independent = sum((choose(u, k) for k in sizes), ZERO)
    if u in sizes:
        return independent
    # Take the largest set first. All remaining sets must cover
    # its complement. If their sizes sum to that, they partition it.
    if n == u:
        return factorial(u) - sum((factorial(k) for k in sizes), ZERO)
    start = max(sizes)
    rest = list(sizes)
    rest.remove(start)
    words = onto(n - start, u - start, free=start)
    ordered = choose(u, start) + words - sum((factorial(k) for k in rest), ZERO)
    covered = independent + words - ln(u).times(n - start)
    tight = coverage_capacity(u, sizes)
    marked = ceildiv(2 * (u - start) * (max(rest) - 1) * SCALE, n - start + 1)
    return Log(
        max(tight.lo, covered.lo),
        min(tight.hi, independent.hi, ordered.hi, covered.hi + marked),
    )


def estimate(s, o, shapes):
    """Each tuple is (edges, present subjects, present objects)."""
    if not shapes or any(type(x) is not int for x in (s, o)):
        raise ValueError("missing profile")
    if any(type(x) is not int or x < 1 for row in shapes for x in row):
        raise ValueError("invalid count")
    n = sum(x for x, _, _ in shapes)
    if n > 2**32:
        raise ValueError("too many rows for this model")
    left = supports(s, [a for _, a, _ in shapes])
    right = supports(o, [b for _, _, b in shapes])
    known = sum((incidence(a, b, m) for m, a, b in shapes), ZERO)
    total = left + right + known
    loose = sum((choose(s * o, m) for m, _, _ in shapes), ZERO)
    return dict(
        edges=n,
        predicates=len(shapes),
        subjects=s,
        objects=o,
        support_subject_bits=left.bits(),
        support_object_bits=right.bits(),
        given_supports_bits=known.bits(),
        joint_bits=total.bits(),
        given_edge_counts_loose_bits=loose.bits(),
    )


def report(src):
    population.reconcile(src)
    left = json.loads((src / "spo.json").read_bytes())
    right = json.loads((src / "pos.json").read_bytes())
    pairs = zip(left["columns"], right["columns"], strict=True)
    shapes = [(n, a, b) for (n, a), (_, b) in pairs]
    # The fixed dictionary includes shared terms in each possible role.
    baseline = Path(__file__).resolve().parents[3] / "results/vldb-wave48/import.json"
    meta = json.loads(baseline.read_bytes())
    s = meta["shared"] + meta["subjects_only"]
    o = meta["shared"] + meta["objects_only"]
    population.require(
        s == left["heads"]
        and meta["triples"] == left["rows"]
        and meta["predicates"] == len(shapes)
        and o == 305877616,
        "role universe",
    )
    verdict = estimate(s, o, shapes)
    return dict(
        schema="predicate-occupancy-v1",
        fixed_dictionary_bytes=meta["files_bytes"]["dictionary.unified"],
        **verdict,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("population", type=Path)
    print(json.dumps(report(parser.parse_args().population), indent=2, sort_keys=True))
