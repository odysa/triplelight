"""Count synthetic stars from their RDF sets and verify physical posting charges."""

from collections import Counter
from io import BytesIO
from math import prod

from factor_joined import joined
from factor_scope import parse, require, variables
from factor_union import profiles


def columns_for(text, patterns):
    """Read only the generated IRI triples. All fixture constants resolve."""
    root, = set.intersection(*(set(variables(a)) for a in patterns))

    def path(pattern):
        key = pattern.index(root)
        leaf = pattern[2-key]
        return pattern[1], key, None if leaf.startswith(b"?") else leaf

    columns = {path(a): Counter() for a in patterns}
    for pred, column, constant in columns:
        values = columns[pred, column, constant]
        for row in BytesIO(text):
            terms = row.split()
            if terms[1] == pred and (constant is None or terms[2-column] == constant):
                values[terms[column]] += 1
    return columns, path


def join_weight(mandatory, key, skip=None):
    weight, probes = 1, 0
    for i, column in enumerate(mandatory):
        probes += int(i != skip)
        weight *= column[key]
        if not weight:
            break
    return weight, probes


def baseline(mandatory, binary):
    """Mandatory totals are positive. Fixture IDs never include the last u64."""
    n = len(mandatory)
    first = min(range(n), key=lambda i: mandatory[i].total())
    require(mandatory[first])
    base = {}
    probes = n + 1
    for key in mandatory[first]:
        weight, counts = join_weight(mandatory, key, skip=first)
        probes += 1 + binary[first] + counts
        if weight:
            base[key] = weight
    return base, probes, len(mandatory[first]) + 1


def exception_work(baseline_cost, mandatory, paths, columns, guards):
    # A live root with a repeated occurrence always incurs a complete
    # mandatory lookup. Only later owners can stop before all guards.
    binary = [p for p in paths if p[-1] is None]
    lower = exact = baseline_cost + sum(2 * len(columns[p]) + 1 for p in binary)
    paid = set()
    for i, current in enumerate(paths):
        for key, degree in columns[current].items():
            if degree <= 1:
                continue
            weight, counts = join_weight(mandatory, key)
            exact += counts
            if len(mandatory) == 1:
                lower += 1
            if not weight:
                continue
            if key not in paid:
                lower += guards + (len(mandatory) if len(mandatory) > 1 else 0)
                paid.add(key)
            for j, other in enumerate(paths):
                if j != i:
                    exact += 1
                    if j < i and columns[other][key] > 1:
                        break
    return lower, exact


def validate(item, text, physical, plan, direct, extra, work):
    query = f"SELECT * WHERE {{ {item.body} }}".encode()
    left, groups = parse(query)
    n = len(left)
    if n == 1:
        (m, q), = profiles(query)
        require(m >= 2 and (m, q) == physical)
    else:
        (width, m, q), = joined(query)
        require(width == n and (n, m, q) == physical)
    optional = [a for arm, _ in groups for a in arm]
    require(plan["exceptions"] == 1)
    require(plan["intersections"] == plan["unions"] == int(m > 0))
    require(plan["sources"] == q and plan["aliases"] == m - q)
    require(plan["races"] == plan["abandoned"] == 0)
    require(plan["heads_bytes"] == (16 * len(optional) if m else 0))

    columns, path = columns_for(text, left + optional)
    mandatory = [columns[path(a)] for a in left]
    base, scan, source_seeks = baseline(mandatory, [int(len(variables(a)) == 2) for a in left])
    paths = [path(a) for a in optional]
    binary = [p for p in paths if p[-1] is None]
    require(len(binary) == m and len(set(binary)) == q)
    unique = [columns[p] for p in set(binary)]
    g, d = len(optional) - m, len(base)
    require(direct == scan + (m + g) * d)
    meetings = repeated = corrected = weight = overlap = 0
    for key, degree in base.items():
        meetings += any(values[key] for values in unique)
        repeated += sum(values[key] > 1 for values in unique)
        overlap += any(values[key] > 1 for values in unique)
        multiplier = prod(max(1, prod(columns[path(atom)][key] for atom in arm)) for arm, _ in groups)
        weight += degree * multiplier
        corrected += multiplier > 1
    require(weight == item.count)
    require((plan["meetings"], plan["repeated"], plan["corrections"]) == (meetings, repeated, corrected))

    lower, exact = exception_work(1 if n == 1 else scan, mandatory, paths, columns, g) if d else (scan, scan)
    require(lower <= exact == extra)
    ceiling = scan + (2 * q + g) * d
    if n == 1:
        budget = 3 * lower // 2
        result = {}
    else:
        require((plan["joined"], plan["live"], plan["base_probes"]) == ((1, d, scan) if m else (0, 0, 0)))
        minimum = budget = scan + g * overlap
        aligned = 0
        if d:
            for values in unique:
                both = sum(key in values for key in base)
                aligned += both
                minimum += both + max(1, both)
                budget += both + min(d, len(values) + 1)
        require(plan["counts"] == scan - source_seeks + aligned + g * overlap)
        require(plan["seeks"] + plan["counts"] == work)
        require(minimum <= work <= budget <= min(ceiling, lower))
        result = dict(mandatory=n, baseline=scan, minimum=minimum, aligned=aligned, guarded=overlap)
    require(work <= min(ceiling, budget))
    require((n + m) * work <= max(n + m, n + 2*q) * direct)
    return dict(roots=d, occurrences=m, postings=q, guards=g, heads_bytes=plan["heads_bytes"],
                exception_lower=lower, direct_ceiling=ceiling, bound=min(ceiling, budget), **result)
