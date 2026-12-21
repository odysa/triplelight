"""Independent finite checks of the linear hashing split and collision bounds."""

import json
from collections import Counter
from hashlib import sha256
from itertools import product

from . import linear_tariff as bounds
from .validate import prove

PRICES = ((0, 0), (0, 1), (1, 0), (1, 1), (1, 4), (2, 1), (3, 1), (4, 1), (5, 1), (7, 2), (17, 4))


def bucket(h, t):
    # Follow the physical refinement sequence by dropping the newest
    # bit whenever the wider residue names an unbuilt bucket.
    width = 1 << (t - 1).bit_length()
    x = h % width
    return x if x < t else x % (width // 2)


def execute(labels):
    """Maintain actual bucket contents. All labels denote distinct keys."""
    visits = migrations = comparisons = 0
    table = [[]]
    for t, h in enumerate(labels):
        if t:
            comparisons += len(table[bucket(h, t)])
            old = t - (1 << (t.bit_length() - 1))
            members = table[old]
            table[old] = []
            table.append([])
            visits += len(members)
            for prev in members:
                end = bucket(prev, t + 1)
                migrations += int(end == t)
                table[end].append(prev)
        table[bucket(h, t + 1)].append(h)
    return comparisons, visits, migrations


def possible(n):
    """Trace one key of each residue backwards through every split."""
    u = 1 << (n.bit_length() - 1)
    states = [{} for _ in range(n)]
    for h in range(2 * u):
        visits = moved = 0
        for t in range(n - 1, 0, -1):
            old = t - (1 << (t.bit_length() - 1))
            if bucket(h, t) == old:
                visits += 1
                moved += int(bucket(h, t + 1) == t)
            states[t - 1][visits, moved] = h
        states[-1][0, 0] = h
    return states


def max_price(states, a, b):
    # Values can be optimized independently because split order is fixed.
    total = 0
    witness = []
    for row in states:
        value, h = max((a * v + b * m, h) for (v, m), h in row.items())
        witness.append(h)
        total += value
    _, visits, moves = execute(witness)
    prove(total == a * visits + b * moves, "split witness failed")
    return total


def all_tuples(n, digest):
    u = 1 << (n.bit_length() - 1)
    pairs = n * (n - 1) // 2
    best = count = 0
    common = [execute([h] * n)[1] for h in range(u)]
    for labels in product(range(u), repeat=n):
        c, h, _ = execute(labels)
        prove(n * h - sum(common[i] for i in labels) <= 2 * (pairs - c), "symmetrization inequality")
        best = max(best, c + h)
        count += 1
        digest.update(bytes((n, *labels, c, h)))
    prove(3 * n - 2 + best == bounds.probes(n), "collision bound")
    return count


def control(n, counts, digest):
    u = 1 << (n.bit_length() - 1)
    states = possible(n)
    counts["residue_arrivals"] += 2 * u * n
    for a, b in PRICES:
        total = max_price(states, a, b)
        prove(total == bounds.tariff(n, a, b), "joint maximum")
        prove(total <= n * bounds.envelope(a, b), "joint envelope")
        counts["price_witnesses"] += 1
        digest.update(f"n={n},a={a},b={b},total={total}\n".encode())
    prove(bounds.tariff(n, 1, 0) == bounds.inspections(n), "inspection formula")
    prove(bounds.tariff(n, 0, 1) == bounds.migrations(n), "migration formula")
    same, residue = bounds.worst_equal(n)
    prove(same == max(bounds.all_equal(n, h) for h in range(u)), "maximum common residue")
    c, h, _ = execute([residue] * n)
    prove(h == same and 3 * n - 2 + c + h == bounds.probes(n), "common residue witness")
    counts["common_witnesses"] += 1


def summary():
    digest = sha256()
    counts = Counter()
    for n in range(1, 8):
        counts["exhaustive_vectors"] += all_tuples(n, digest)
    for n in range(1, 129):
        control(n, counts, digest)
    examples = []
    for n in (15, 16, 64, 256, 384, 4095, 4096, 4097, 524288, 655360, 786432, (1 << 20) - 1):
        h, residue = bounds.worst_equal(n)
        examples.append(
            dict(
                n=n,
                inspections=bounds.inspections(n),
                migrations=bounds.migrations(n),
                joint=bounds.tariff(n, 1, 1),
                probes=bounds.probes(n),
                common_residue=residue,
                common_visits=h,
            )
        )
    return dict(
        schema=1,
        counts=counts,
        examples=examples,
        sha256=digest.hexdigest(),
        prices=[dict(a=a, b=b, envelope=str(bounds.envelope(a, b))) for a, b in PRICES],
    )


if __name__ == "__main__":
    print(json.dumps(summary(), sort_keys=True, indent=2))
