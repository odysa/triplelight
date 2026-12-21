"""Reference model for counting private OPTIONAL arms over an ordered union."""

import argparse
from collections import Counter
from itertools import product
import json
from math import prod
from pathlib import Path

from factor_fixtures import Fixture
from factor_scope import (MANIFEST, RECEIPTS, digest, labels, mirror, observations_for,
                          parse, pinned, relevant, require, screen, variables)


def contribution(degrees, boundaries, guard):
    """Pad a whole failed group exactly once."""
    groups = [guard]
    for i, n in enumerate(degrees):
        if i and boundaries & (1 << (i-1)):
            groups.append(1)
        groups[-1] *= n
    return prod(max(1, n) for n in groups)


def access(base, columns, binary, final, guards, boundaries, positions):
    """Count logical work independently of term IDs and index layouts."""
    n = len(base)
    physical = len(columns)
    logical = len(positions)
    last = n - 1 if final else None
    rows = list(zip(*(columns[i] for i in positions), strict=True))
    pads = [int(not guards or k % 2) for k in range(n)]
    expected = sum(base[k] * contribution(row, boundaries, pads[k]) for k, row in enumerate(rows))
    if not sum(base):
        require(expected == 0)
        return 1, 1, 1
    d = sum(x > 0 for x in base)
    terminal = int(not final or not base[-1])
    direct = 1 + (1 + logical + binary + guards) * d + terminal
    postings = sum(x > 0 for row in rows for x in row)
    terminals = sum(not final or not x for x in rows[-1])
    repeated = sum(x > 1 for row in rows for x in row)
    overlap = sum(base[k] > 0 and max(row) > 1 for k, row in enumerate(rows))
    lower = 1 + 2 * postings + terminals + repeated + guards * overlap

    # Pending positions are monotone. Exhausted positions stay at n.
    heads = [-1] * physical
    target, previous, optional = 0, None, False
    total, work = sum(base), 1
    while True:
        if optional:
            for i, support in enumerate(columns):
                if heads[i] < target:
                    work += 1
                    key = target
                    while key < n and not support[key]:
                        key += 1
                    heads[i] = key
            root = min(heads)
        else:
            work += 1
            root = target
            while root < n and not base[root]:
                root += 1
        if root == n:
            break
        if root == previous:
            work += heads.count(root)
            degrees = [columns[i][root] if heads[i] == root else 0 for i in positions]
            if max(degrees) > 1:
                work += binary + guards
                total += base[root] * (contribution(degrees, boundaries, pads[root]) - 1)
            if root == last:
                break
            target, previous = root + 1, None
        else:
            target = previous = root
        optional = not optional
    require(total == expected)
    require(work <= 1 + (1 + 2 * physical + binary + guards) * d + terminal)
    require((logical + 1) * work <= max(logical + 1, 2 * physical + 1) * direct)
    require(2 * work <= 3 * lower)
    return work, direct, lower


def verify(positions, n):
    results = Counter()
    vectors = tuple(product(range(3), repeat=n))
    for binary in (0, 1):
        for left in product(range(2 + binary), repeat=n):
            for arms in product(vectors, repeat=1 + max(positions)):
                for final, guards, mask in product((False, True), (0, 2), range(1 << (len(positions)-1))):
                    w, d, lower = access(left, arms, binary, final, guards, mask, positions)
                    results["assignments"] += 1
                    results["tight_lower"] += int(2 * w == 3 * lower)
                    results["more_than_lower_comparator"] += int(w > min(d, lower))
                    results["more_than_direct"] += int(w > d)
    return results


def exhaustive():
    return {
        "two": verify((0, 1), 3),
        "three": verify((0, 1, 2), 2),
        "duplicate": verify((0, 0), 3),
        "separated_duplicate": verify((0, 1, 0), 2),
    }


def profiles(query):
    """Single mandatory stars and the number of distinct directed postings."""
    left, arms = parse(query)
    if "eligible" not in labels(left, arms):
        return []
    optional = [a for arm, _ in arms for a in arm]
    answer = []
    for i, base in enumerate(left):
        possible = set(variables(base))
        if any(i != j and possible.intersection(variables(other)) for j, other in enumerate(left)):
            continue
        keys = [(a[1], a[0] in possible) for a in optional
                if len(variables(a)) == 2 and possible.intersection(variables(a))]
        if keys:
            answer.append((len(keys), len(set(keys))))
    return answer


def applicability(root, folder):
    pool = pinned(root)
    _, jena, counts = observations_for(pool, folder)
    chosen = {case.key for _, case, _ in screen(pool, folder)}
    seen, histogram, references = Counter(), Counter(), Counter()
    cohort = []
    for case in relevant(pool):
        widths = profiles(case.query)
        if not widths:
            continue
        seen["single_or_multiple"] += 1
        if all(m == 1 for m, _ in widths):
            continue
        cohort.append(bytes.fromhex(digest(mirror(case.query))))
        seen["has_single_also"] += int(any(m == 1 for m, _ in widths))
        seen["prior_screen"] += int(case.key in chosen)
        seen["known_select_lengths"] += int(counts[case.key] is not None)
        for m, q in widths:
            if m > 1:
                histogram[str(m)] += 1
                seen["aliases"] += int(m != q)
        previous = jena[case.key]
        if isinstance(previous, list):
            require(previous[0] == counts[case.key])
            references["equal_lengths"] += 1
            references["rows"] += previous[0]
        else:
            references[previous] += 1
    return dict(manifest=MANIFEST, reports=RECEIPTS, mirrors=digest(b"".join(sorted(cohort))),
                assigned=len(cohort), widths=histogram, totals=seen, prior_jena=references)


def additional(size):
    """Six new cases over the unchanged graph. No new predicates or native IDs."""
    base = "?x1 <urn:mass:role> <urn:mass:base>"
    dense = "?x1 <urn:mass:dense> ?x2"
    sparse = "?x1 <urn:mass:sparse> ?x3"
    away = "?x1 <urn:mass:away> ?x4"
    yield Fixture("aligned", base + f" OPTIONAL {{ {dense} }} OPTIONAL {{ ?x1 <urn:mass:role> ?x3 }}",
                  2 * size, 0)
    yield Fixture("conjunction", base + f" OPTIONAL {{ {dense} . {sparse} }}", size + 128, 0)
    yield Fixture("late_copy", base + f" OPTIONAL {{ {dense} . {away} }} OPTIONAL {{ {sparse} }}",
                  size + 48, 0)
    yield Fixture("binary_overlap", dense + f" OPTIONAL {{ {sparse} }} OPTIONAL {{ ?x4 <urn:mass:back> ?x1 }}",
                  2 * (size + 112), 0)
    wide = "".join(f" OPTIONAL {{ ?x1 <urn:mass:dense> ?x{i} }}" for i in range(2,17))
    yield Fixture("fifteen", base + wide, size * (1 << 15), 0)
    skew = "".join(f" OPTIONAL {{ ?x1 <urn:mass:spike> ?x{i} }}" for i in (2,3))
    yield Fixture("double_spike", base + skew, (4 * size) ** 2 + size - 1, 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pinned", type=Path, help="verified local query source for static scope")
    args = parser.parse_args()
    result = dict(exhaustive=exhaustive())
    if args.pinned:
        result["scope"] = applicability(args.pinned, Path(__file__).resolve().parents[2] / "results/vldb-wave75")
    print(json.dumps(result, indent=2, sort_keys=True))
