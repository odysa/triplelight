"""Count each synthetic star from its RDF set and verify the physical posting charges."""

from collections import Counter
from io import BytesIO
from math import prod

from factor_scope import parse, require, variables
from factor_union import profiles


def validate(item, text, physical, plan, direct, extra, work):
    query = f"SELECT * WHERE {{ {item.body} }}".encode()
    (m, q), = profiles(query)
    require(m >= 2 and (m, q) == physical)
    left, groups = parse(query)
    require(len(left) == 1)
    optional = [a for arm, _ in groups for a in arm]
    shared = set(variables(left[0])).intersection(*(variables(a) for a in optional))
    root, = shared
    require(plan["intersections"] == plan["exceptions"] == plan["unions"] == 1)
    require(plan["sources"] == q and plan["aliases"] == m - q)
    require(plan["races"] == plan["abandoned"] == 0)
    require(plan["heads_bytes"] == 16 * len(optional))

    def path(pattern):
        key = pattern.index(root)
        leaf = pattern[2-key]
        return pattern[1], key, None if leaf.startswith(b"?") else leaf

    columns = {path(a): Counter() for a in left + optional}
    for pred, column, constant in columns:
        values = columns[pred, column, constant]
        for row in BytesIO(text):
            terms = row.split()
            if terms[1] == pred and (constant is None or terms[2-column] == constant):
                values[terms[column]] += 1

    base = columns[path(left[0])]
    paths = [path(a) for a in optional]
    binary = [p for p in paths if p[-1] is None]
    require(len(binary) == m and len(set(binary)) == q)
    unique = [columns[p] for p in set(binary)]
    g, b, d = len(optional) - m, int(len(variables(left[0])) == 2), len(base)
    # All fixture constants resolve. None of their IDs is the terminal maximum.
    require(direct == 2 + (1 + m + g + b) * d)
    meetings = repeated = corrected = weight = 0
    for key, degree in base.items():
        meetings += any(values[key] for values in unique)
        repeated += sum(values[key] > 1 for values in unique)
        multiplier = prod(max(1, prod(columns[path(atom)][key] for atom in arm)) for arm, _ in groups)
        weight += degree * multiplier
        corrected += multiplier > 1
    require(weight == item.count)
    require((plan["meetings"], plan["repeated"], plan["corrections"]) == (meetings, repeated, corrected))

    # The first repeating occurrence on each matching root must inspect all
    # the unary guards. Later occurrences can stop at the first earlier owner.
    postings = sum(len(columns[p]) for p in binary)
    lower = exact = 1 + 2 * postings + m
    paid = set()
    for i, current in enumerate(paths):
        for key, degree in columns[current].items():
            if degree <= 1:
                continue
            exact += 1
            lower += 1
            if key not in base:
                continue
            if key not in paid:
                lower += g
                paid.add(key)
            for j, other in enumerate(paths):
                if j != i:
                    exact += 1
                    if j < i and columns[other][key] > 1:
                        break
    require(lower <= exact == extra)
    ceiling = 2 + (1 + 2 * q + b + g) * d
    require(work <= ceiling and 2 * work <= 3 * lower)
    require((1 + m) * work <= max(1 + m, 1 + 2*q) * direct)
    return dict(roots=d, occurrences=m, postings=q, guards=g, heads_bytes=plan["heads_bytes"],
                exception_lower=lower, direct_ceiling=ceiling, bound=min(ceiling, 3 * lower // 2))
