"""Compare decomposition to direct Cartesian enumeration and all blank permutations."""

from collections import Counter
from hashlib import sha256
from itertools import permutations, product
import json

from .blanks import components, normalize
from math import factorial
from .partition import finest, require


def encode(item):
    return json.dumps(item, separators=(",", ":"), sort_keys=True).encode("ascii")


def partitions(n):
    if not n:
        yield ()
        return
    for part in partitions(n - 1):
        yield (*part, (n - 1,))
        for i in range(len(part)):
            yield (*part[:i], (*part[i], n - 1), *part[i + 1 :])


def reconstructs(bag, blocks):
    # Directly enumerate the Cartesian product, including absent keys.
    count = sum(bag.values())
    if count == 0:
        return True
    hist = []
    for block in blocks:
        m = Counter()
        for row, value in bag.items():
            m[tuple(row[i] for i in block)] += value
        hist.append(m)
    for entries in product(*(h.items() for h in hist)):
        merged = {}
        mass = 1
        for block, (vals, freq) in zip(blocks, entries, strict=True):
            merged.update(zip(block, vals, strict=True))
            mass *= freq
        row = tuple(merged[i] for i in range(len(merged)))
        if bag.get(row, 0) * count ** (len(blocks) - 1) != mass:
            return False
    return True


def verify(bag, n):
    found = finest(bag, n)
    nv = found.variable_columns
    width = found.widest_prefix
    require(2**width <= max(1, len(bag)), "too many independent factors")
    cap = max(nv - 1, 0) + found.joins * (1 + max(0, width - 1).bit_length())
    require(found.calls <= cap, "excess queries")
    return found


def score(bag, blocks):
    rows = {tuple((1, str(k)) for k in row): n for row, n in bag.items()}
    groups = list(components(rows, blocks))
    width = max((len(g) for g, _ in groups), default=0)
    work = 0
    for cluster, entries in groups:
        work += factorial(len(cluster)) * sum(len(record) for _, record, _ in entries)
    return width, work


def all_bags():
    domain = list(product(range(2), repeat=3))
    catalog = list(partitions(3))
    digest = sha256()
    summary = Counter()
    for multiplicities in product(range(3), repeat=len(domain)):
        bag = {row: v for row, v in zip(domain, multiplicities, strict=True) if v}
        found = verify(bag, 3)
        valid = [p for p in catalog if reconstructs(bag, p)]
        maximum = max(map(len, valid))
        require([p for p in valid if len(p) == maximum] == [found.blocks], "wrong finest partition")
        width, work = score(bag, found.blocks)
        for part in valid:
            old_width, old_work = score(bag, part)
            require(width <= old_width and work <= old_work, "more permutation work")
            summary.update(
                comparisons=1, smaller_width=int(width < old_width), cheaper=int(work < old_work)
            )
        summary.update(bags=1, calls=found.calls, partitions=len(catalog))
        digest.update(encode([multiplicities, found.blocks]) + b"\n")
    return dict(summary, sha256=digest.hexdigest())


def blank_quotient():
    domain = list(product(range(3), repeat=2))
    names = list(permutations(range(3)))
    left, right = {}, {}
    digest = sha256()
    for choose in product(range(2), repeat=len(domain)):
        selected = [e for e, live in zip(domain, choose, strict=True) if live]
        rows = [
            {c: dict(type="bnode", value=str(v)) for c, v in zip("xy", edge, strict=True)}
            for edge in selected
        ]
        actual = normalize("xy", rows)["sha256"]
        expected = min(tuple(sorted((p[a], p[b]) for a, b in selected)) for p in names)
        require(left.setdefault(expected, actual) == actual, "false difference")
        require(right.setdefault(actual, expected) == expected, "false equivalence")
        digest.update(encode([choose, actual, expected]) + b"\n")
    return dict(
        bags=2 ** len(domain), permutations=len(names), classes=len(left), sha256=digest.hexdigest()
    )


def power():
    output = []
    for n in (1, 2, 4, 6, 7, 8, 16, 32, 64):
        bag = {pair: 1 for pair in product(range(n), repeat=2)}
        found = verify(bag, 2)
        a, b = score(bag, ((0, 1),)), score(bag, found.blocks)
        require(a == (n, 2 * n * n * factorial(n)) and b == (1, 2 * n), "unexpected kernel size")
        output.append(dict(symbols=n, distinct=n * n, raw=list(a), separated=list(b), calls=found.calls))
    return output


def lower_family(k, n):
    basis = list(product(range(2), repeat=k))
    counts = Counter()
    seen = set()
    for copies in product(range(k), repeat=n - k):
        layout = (*range(k), *copies)
        bag = {tuple(row[j] for j in layout): 1 for row in basis}
        found = verify(bag, n)
        expected = tuple(tuple(j for j, t in enumerate(layout) if i == t) for i in range(k))
        require(expected == found.blocks, "mixed independent bits")
        seen.add(found.blocks)
        counts[found.calls] += 1
    require(len(seen) == k ** (n - k), "partition collision")
    return dict(columns=n, rows=len(basis), partitions=len(seen), query_histogram=counts)


if __name__ == "__main__":
    output = dict(weights=all_bags(), blanks=blank_quotient(), lower=lower_family(4, 8), square=power())
    print(json.dumps(output, sort_keys=True, indent=2))
