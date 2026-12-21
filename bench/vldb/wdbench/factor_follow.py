"""Check speculative degree costs with an independent ordered sequence model."""

from collections import Counter
from itertools import product
import json

from factor_fixtures import Fixture
from factor_scope import require
from factor_union import contribution


def simulate(left, columns, binary, final, guards, mask, positions, active):
    """For each turn locate the next root directly in a small array."""
    n = len(left)
    if not any(left):
        return 1, 0, 0, 0
    last = n - 1 if final else None
    heads = [-1] * len(columns)
    target = 0
    optional = held = False
    work = 1
    rows = list(zip(*(columns[j] for j in positions), strict=True))
    credit = misses = hits = grants = 0
    total = sum(left)
    while True:
        ready = set()
        if optional:
            for j, source in enumerate(columns):
                if heads[j] >= target:
                    continue
                if heads[j] >= 0:
                    credit += 1
                    grants += 1
                if active and held and credit:
                    work += 1
                    if source[target]:
                        heads[j] = target
                        ready.add(j)
                        credit += 1
                        hits += 1
                        continue
                    credit -= 1
                    misses += 1
                work += 1
                i = target
                while i < n and not source[i]:
                    i += 1
                heads[j] = i
            key = min(heads)
        else:
            work += 1
            key = target
            while key < n and not left[key]:
                key += 1
        if key == n:
            break
        if held and key == target:
            aligned = 0
            for j, k in enumerate(heads):
                if k == key:
                    work += int(j not in ready)
                    heads[j] = -1
                    aligned += 1
            if key != last:
                credit += aligned - 1
                grants += aligned - 1
            if max(rows[key]) > 1:
                work += binary + guards
                if not binary:
                    credit += 1
                    grants += 1
                total += left[key] * (contribution(rows[key], mask, int(not guards or key % 2)) - 1)
            if key == last:
                break
            target = key + 1
            held = False
        elif optional and key == last and len(positions) == 1:
            work += 1
            if max(rows[key]) > 1:
                work += 1
                if left[key]:
                    work += guards
                    total += left[key] * (contribution(rows[key], mask, int(not guards or key % 2)) - 1)
            break
        else:
            target = key
            held = True
        optional = not optional
    require(total == sum(x * contribution(r, mask, int(not guards or i % 2))
                         for i, (x, r) in enumerate(zip(left, rows, strict=True))))
    return work, misses, hits, grants


def single(left, columns, binary, final, guards, mask, positions):
    q, m = len(columns), len(positions)
    d = sum(x > 0 for x in left)
    direct = 1 + (1 + binary + m + guards) * d + int(not final or not left[-1])
    postings = sum(sum(x > 0 for x in columns[j]) for j in positions)
    terminal = sum(not final or not columns[j][-1] for j in positions)
    repeated = sum(sum(x > 1 for x in columns[j]) for j in positions)
    overlap = sum(x > 0 and any(c[i] > 1 for c in columns) for i, x in enumerate(left))
    lower = 1 + 2 * postings + terminal + repeated + guards * overlap
    if not d:
        direct = lower = 1
    w, _, _, _ = simulate(left, columns, binary, final, guards, mask, positions, False)
    a, miss, hits, credits = simulate(left, columns, binary, final, guards, mask, positions, True)
    require(a == w + miss - hits and miss <= credits + hits)
    require(2 * (w + credits) <= 3 * lower)
    require((1 + m) * a <= max(1 + m, 1 + 2*q) * direct)
    return a, w, direct, miss, hits


def base(n, live, columns, final):
    """Joined roots. Positions of surviving mandatory keys are given."""
    keys = [k for k, x in enumerate(live) if x]
    q, d = len(columns), len(keys)
    direct = n * (d + 1) + q * d
    w = n * (d + 1)
    misses = hits = 0
    for col in columns:
        head = -1
        previous = False
        for key in keys:
            if previous:
                hits += int(col[key])
                misses += int(not col[key])
            if head < key:
                w += 1
                head = key
                while head < len(live) and not col[head]:
                    head += 1
            previous = head == key
            w += int(previous)
    a = w + misses - hits
    exception_floor = n * (d + 1) + sum(2 * sum(c) + int(not final or not c[-1]) for c in columns)
    require((2*n + 2*q) * a <= (2*n + 3*q) * w)
    require((n + q) * a <= (n + 2*q) * direct)
    require(2 * a <= 3 * exception_floor)
    return a, w, direct, misses, hits


def outcomes(results):
    stats = Counter()
    for a, w, direct, misses, hits in results:
        stats["assignments"] += 1
        stats["fewer" if a < w else "more" if a > w else "equal"] += 1
        stats["above_direct"] += int(a > direct)
        stats["point_reads"] += misses + hits
        stats["point_hits"] += hits
    return stats


def check_single(n, positions):
    vectors = tuple(product(range(3), repeat=n))
    return outcomes(single(left, columns, binary, final, g, mask, positions)
                    for binary in (0, 1)
                    for left in product(range(2 + binary), repeat=n)
                    for columns in product(vectors, repeat=max(positions) + 1)
                    for final, g, mask in product((False, True), (0, 1), range(1 << (len(positions) - 1))))


def check_joined(n, q):
    vectors = tuple(product((False, True), repeat=4))
    return outcomes(base(n, live, columns, final)
                    for live in vectors for columns in product(vectors, repeat=q) for final in (False, True))


def exhaustive():
    return dict(single=check_single(4, (0,)), merged=check_single(3, (0, 1)), three=check_single(2, (0, 1, 2)),
                alias=check_single(3, (0, 0)), joined_two=check_joined(2, 2), joined_three=check_joined(3, 3))


def alternating(size):
    """Extend the prior graph with a separate fixed-width lexical domain."""
    for i in range(size):
        key = f"<urn:follow:k{i:06d}>"
        predicates = [("role", "ok"), ("gate", "ok")]
        if i % 2 == 0:
            predicates.extend([("hot", "v"), ("hot", "w"), ("cold", "v")])
        for p, o in predicates:
            yield f"{key} <urn:follow:{p}> <urn:follow:{o}> .\n".encode()


def additional(size):
    anchor = "?x1 <urn:follow:role> <urn:follow:ok>"
    pair = anchor + " . ?x1 <urn:follow:gate> <urn:follow:ok>"
    hot = "OPTIONAL { ?x1 <urn:follow:hot> ?x2 }"
    cold = "OPTIONAL { ?x1 <urn:follow:cold> ?x3 }"
    full = "OPTIONAL { ?x1 <urn:follow:gate> ?x4 }"
    count = size + size // 2
    yield Fixture("unit_dense", f"{anchor} {full}", size, 0)
    yield Fixture("alternating_single", f"{anchor} {hot}", count, 0)
    yield Fixture("alternating_union", f"{anchor} {hot} {cold}", count, 0)
    yield Fixture("alternating_join", f"{pair} {hot} {cold}", count, 0)
    yield Fixture("mixed_join", f"{pair} {hot} {full}", count, 0)
    yield Fixture("mixed_union", f"{anchor} {hot} {full}", count, 0)


if __name__ == "__main__":
    print(json.dumps(exhaustive(), indent=2, sort_keys=True))
