"""Complete scalar prefix and bit-parallel binary cut enumeration."""

from collections import Counter
from functools import lru_cache
from itertools import product


def require(ok, label):
    if not ok:
        raise ValueError(label)


def dot(left, right):
    return sum(x * y for x, y in zip(left, right, strict=True))


def sub(left, right):
    return tuple(x - y for x, y in zip(left, right, strict=True))


def charges(streams, lengths, caps):
    hits = Counter()
    for walk, amount in zip(streams.values(), lengths, strict=True):
        require(0 <= amount <= len(walk.cells), "prefix overrun")
        hits.update(walk.cells[:amount])
    return tuple(sum(min(k, count) for count in hits.values()) for k in caps)


def direct(streams, spans, constraints, prices, exhaust, counts):
    """Check prefix feasibility using FIFO verdict tables, independently of cut clauses."""
    caps, weights = zip(*prices, strict=True)
    width = max(Counter(role for role, _ in streams).values())
    require(caps[-1] == width and min(weights) > 0, "strict event price")
    if not exhaust:
        # Every pair is negative. Only a fully exhausted side can settle a demand.
        # Deleting a nonempty proper prefix strictly lowers the linear charge.
        for i, j, table in constraints:
            end_i, end_j = spans[i][-1], spans[j][-1]
            require(
                all(
                    value == (a == end_i or b == end_j)
                    for a, row in enumerate(table)
                    for b, value in enumerate(row)
                ),
                "endpoint restriction on a positive pair",
            )
        spans = [(0, span[-1]) for span in spans]
    floors = None
    least = None
    good = {}
    visited = feasible = 0
    for lengths in product(*spans):
        visited += 1
        for i, j, table in constraints:
            if not table[lengths[i]][lengths[j]]:
                break
        else:
            feasible += 1
            row = charges(streams, lengths, caps)
            floors = row if floors is None else tuple(map(min, row, floors))
            value = dot(row, weights)
            if least is None or value < least:
                least = value
                good.clear()
            if value == least:
                good[lengths] = row
    counts["prefix_vectors" if exhaust else "endpoint_vectors"] += visited
    counts["feasible_examined"] += feasible
    require(bool(good), "empty feasible set")
    return least, good, floors


def indices(n):
    while n:
        bit = n & -n
        yield bit.bit_length() - 1
        n ^= bit


def bits(values):
    return sum(1 << i for i, v in enumerate(values) if v)


@lru_cache(maxsize=2)
def columns(n):
    """Bit t in column j is vertex j's side in assignment t."""
    require(2 <= n <= 22, "binary truth table too large")
    universe = (1 << (1 << (n - 2))) - 1
    # For bit j of the assignment number, alternate runs of 2**j zeros and ones.
    out = [universe, 0]
    for i in range(n - 2):
        run = 1 << i
        pattern = ((1 << run) - 1) << run
        for power in range(i + 1, n - 2):
            pattern |= pattern << (1 << power)
        out.append(pattern)
    return out


def cut_charge(arcs, side):
    return sum(w for u, v, w in arcs if (side >> u) & 1 and not (side >> v) & 1)


def batch(side, arcs):
    """Add the crossing costs separately on every assignment using bit planes."""
    planes = []
    for u, v, w in arcs:
        require(w >= 0, "negative capacity")
        crossing = side[u] & ~side[v]
        for i in indices(w):
            carry = crossing
            while carry:
                while i >= len(planes):
                    planes.append(0)
                carry, planes[i] = carry & planes[i], carry ^ planes[i]
                i += 1
    best = side[0]
    price = 0
    for j in reversed(range(len(planes))):
        zeros = best & ~planes[j]
        if zeros:
            best = zeros
        else:
            price |= 1 << j
    return price, best


def minimum(n, arcs, limit=18):
    """Enumerate the full table in pieces with at most 2**limit lanes."""
    free = n - 2
    require(free <= 24, "unregistered cut size")
    split = min(free, limit)
    sides = columns(split + 2)
    least = None
    cuts = set()
    for hi in range(1 << (free - split)):
        high = [sides[0] if hi >> i & 1 else 0 for i in range(free - split)]
        price, mask = batch(sides + high, arcs)
        if least is None or price < least:
            least = price
            cuts.clear()
        if price == least:
            cuts.update(1 | (lo << 2) | (hi << (split + 2)) for lo in indices(mask))
    price = least
    require(all(cut_charge(arcs, s) == price for s in cuts), "scalar winning cut cost")
    return price, cuts


def self_test(rng):
    count = 0
    for n in range(2, 11):
        for _ in range(20):
            # Include self loops, parallel arcs, zero and multi-bit capacities.
            arcs = [
                (rng.randrange(n), rng.randrange(n), rng.randrange(257))
                for _ in range(rng.randrange(4 * n + 1))
            ]
            costs = {1 | (i << 2): cut_charge(arcs, 1 | (i << 2)) for i in range(1 << (n - 2))}
            value = min(costs.values())
            want = {mask for mask, charge in costs.items() if charge == value}
            require(minimum(n, arcs, 4) == (value, want), "binary cut enumeration")
            count += len(costs)
    return count


def graph_minima(tap, expected, counts):
    graph = tap.graph
    n = len(graph.edges)
    arcs = [(graph.to[i + 1], graph.to[i], graph.capacity[i]) for i in range(0, len(graph.to), 2)]
    price, cuts = minimum(n, arcs)
    require(price == expected, "binary cut optimum")
    counts.update(binary_cuts=1 << (n - 2), minimum_cuts=len(cuts))
    return cuts
