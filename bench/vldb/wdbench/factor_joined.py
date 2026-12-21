"""Reference for a mandatory star scan joined directly with OPTIONAL heads."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from factor_fixtures import Fixture
from factor_scope import (MANIFEST, RECEIPTS, digest, labels, mirror, observations_for,
                          parse, pinned, relevant, require, screen, variables)
from factor_union import contribution, profiles


def access(base, binary, columns, positions, guards, final, boundaries):
    """Compare exact bag weights and count probes using abstract ordered positions."""
    n, q, m = len(base), len(columns), len(positions)
    first = min(range(n), key=lambda i: sum(base[i]))
    if not sum(base[first]):
        return n, n, n
    size = len(base[first])
    rows = list(zip(*(columns[i] for i in positions), strict=True)) if positions else [()] * size
    live = {}
    baseline = n + int(not final or not base[first][-1])
    for key, degree in enumerate(base[first]):
        if not degree:
            continue
        baseline += 1 + binary[first]
        weight = degree
        for i in range(n):
            if i == first:
                continue
            baseline += 1
            weight *= base[i][key]
            if not weight:
                break
        if weight:
            live[key] = weight
    d = len(live)
    direct = baseline + (m + guards) * d
    if not d:
        return baseline, direct, baseline
    overlap = sum(max(rows[k], default=0) > 1 for k in live)
    postings = sum(x > 0 for row in rows for x in row)
    terminals = sum(not final or not x for x in rows[-1])
    lower = baseline + 2 * postings + terminals + (n + guards) * overlap
    work = baseline
    heads = [-1] * q
    actual = expected = 0
    for key, weight in live.items():
        guard = int(not guards or key % 2)
        expected += weight * contribution(rows[key], boundaries, guard)
        actual += weight
        for i, support in enumerate(columns):
            if heads[i] < key:
                work += 1
                pos = key
                while pos < size and not support[pos]:
                    pos += 1
                heads[i] = pos
        if key not in heads:
            continue
        work += heads.count(key)
        degrees = [columns[i][key] if heads[i] == key else 0 for i in positions]
        if max(degrees) > 1:
            work += guards
            actual += weight * (contribution(degrees, boundaries, guard) - 1)
    require(actual == expected)
    minimum = maximum = baseline + guards * overlap
    for col in columns:
        aligned = sum(col[k] > 0 for k in live)
        terminal = int(not final or not col[-1])
        minimum += aligned + max(1, aligned)
        maximum += aligned + min(d, sum(x > 0 for x in col) + terminal)
    require(minimum <= work <= maximum)
    require(maximum <= lower and maximum <= baseline + (2 * q + guards) * d)
    require((n + m) * work <= max(n + m, n + 2 * q) * direct)
    return work, direct, lower


def verify(positions, size):
    vectors = tuple(product(range(3), repeat=size))
    width = 1 + max(positions, default=-1)
    results = Counter()
    for fixed in product(range(2), repeat=size):
        for repeatable in vectors:
            if not any(fixed) or not any(repeatable):
                continue
            for columns in product(vectors, repeat=width):
                cuts = range(1 << max(0, len(positions)-1))
                for final, guards, mask in product((False, True), (0, 1), cuts):
                    w, d, lower = access([fixed, repeatable], [0, 1], columns, positions, guards, final, mask)
                    results["assignments"] += 1
                    results["more_than_direct"] += int(w > d)
                    results["equal_to_lower"] += int(w == lower)
                    results["below_both"] += int(w < min(d, lower))
    return results


def exhaustive():
    return {"guards": verify((), 3), "one": verify((0,), 3), "two": verify((0, 1), 2),
            "duplicate": verify((0, 0), 3), "three": verify((0, 1, 2), 2)}


def joined(query):
    """Recognize each nontrivial base sharing a root with its OPTIONAL groups."""
    left, arms = parse(query)
    if "eligible" not in labels(left, arms):
        return []
    optional = [a for arm, _ in arms for a in arm]
    answer = []
    for key, n in Counter(v for a in left for v in variables(a)).items():
        if n < 2:
            continue
        spokes = [a for a in optional if key in variables(a)]
        if spokes:
            keys = [(a[1], a[0] == key) for a in spokes if len(variables(a)) == 2]
            answer.append((n, len(keys), len(set(keys))))
    return answer


def applicability(root, folder):
    pool = pinned(root)
    ids, jena, counts = observations_for(pool, folder)
    chosen = {case.key for _, case, _ in screen(pool, folder)}
    seen, histogram, references = Counter(), Counter(), Counter()
    cohort = []
    for case in relevant(pool):
        left, arms = parse(case.query)
        if "eligible" not in labels(left, arms):
            continue
        seen["eligible"] += 1
        old = bool(profiles(case.query))
        widths = [(n, m, q) for n, m, q in joined(case.query) if m > 0]
        seen["single_mandatory"] += int(old)
        seen["combined"] += int(old or bool(widths))
        if not widths:
            if not old:
                seen["only_guards" if arms else "mandatory_only"] += 1
            continue
        cohort.append(bytes.fromhex(digest(mirror(case.query))))
        seen["has_single_mandatory_also"] += int(old)
        seen["prior_screen"] += int(case.key in chosen)
        seen["known_select_lengths"] += int(counts[case.key] is not None)
        seen["prior_select_failures"] += int(ids[case.key] in ("memory_limit", "timeout"))
        for n, m, q in widths:
            histogram[f"{n}/{m}/{q}"] += 1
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
    anchor = "?x1 <urn:mass:role> <urn:mass:base>"
    gate = "?x1 <urn:mass:gate> <urn:mass:in>"
    dense = "?x1 <urn:mass:dense> ?x2"
    sparse = "?x1 <urn:mass:sparse> ?x3"
    base = f"{anchor} . {dense}"
    fixed = f"{anchor} . {gate}"
    copy = "OPTIONAL { ?x1 <urn:mass:dense> ?x4 }"
    yield Fixture("joined_aligned", fixed + f" {copy} OPTIONAL {{ ?x1 <urn:mass:role> ?x5 }}", 2 * (size - 16), 0)
    yield Fixture("joined_alias", base + f" {copy} OPTIONAL {{ ?x1 <urn:mass:dense> ?x5 }}", 8 * size, 0)
    yield Fixture("joined_failed", base + f" OPTIONAL {{ {gate} . {sparse} }} OPTIONAL {{ ?x4 <urn:mass:back> ?x1 }}",
                  2 * (size + 16), 0)
    yield Fixture("joined_binary", f"{dense} . {sparse} {copy}", 320, 0)
    yield Fixture("joined_disjoint", anchor + " . ?x1 <urn:mass:away> ?x2 OPTIONAL { ?x1 <urn:mass:spike> ?x3 }", 0, 0)
    yield Fixture("joined_guard", fixed + " OPTIONAL { ?x1 <urn:mass:dense> <urn:mass:v0> }", size - 16, 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pinned", type=Path, help="verified local query source for static scope")
    args = parser.parse_args()
    result = dict(exhaustive=exhaustive())
    if args.pinned:
        result["scope"] = applicability(args.pinned, Path(__file__).resolve().parents[2] / "results/vldb-wave75")
    print(json.dumps(result, indent=2, sort_keys=True))
