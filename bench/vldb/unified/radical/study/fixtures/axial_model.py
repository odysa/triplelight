"""Independent small instances for a single physical axial-run grammar."""

from collections import Counter, defaultdict
from itertools import combinations, permutations, product
from random import Random

ORDERS = list(permutations(range(3)))
PRICES = (3, 5, 3)


def lines(rows):
    for axis in range(3):
        grouped = defaultdict(list)
        for index, row in enumerate(rows):
            grouped[row[:axis]+row[axis+1:]].append(index)
        for line in grouped.values():
            line.sort(key=lambda i: rows[i][axis])
            for x, y in zip(line, line[1:]):
                yield axis, x, y


def packing(n, bonds):
    """Selected edges must form a union of disjoint axial paths."""
    previous = set()
    next_step = {}
    for _, x, y in bonds:
        next_step[x] = y
        previous.add(y)
    chains = []
    owner = [None]*n
    for i in range(n):
        if i in previous:
            continue
        path = []
        while True:
            assert owner[i] is None
            owner[i] = len(chains)
            path.append(i)
            if i not in next_step:
                break
            i = next_step[i]
        chains.append(path)
    assert all(k is not None for k in owner)
    return chains, owner


def topo(chains, owner, arcs):
    waits = [set() for _ in chains]
    for _, i, j in arcs:
        if owner[i] != owner[j]:
            waits[owner[j]].add(owner[i])
    used = set()
    out = []
    while len(used) < len(chains):
        for k, dependencies in enumerate(waits):
            if k not in used and dependencies <= used:
                used.add(k)
                out.extend(chains[k])
                break
        else:
            return None
    return out


def intersects(rows, a, b):
    u, x, y = a
    v, i, j = b
    if u == v:
        return False
    return all(max(rows[x][d], rows[i][d]) <= min(rows[y][d], rows[j][d])
               for d in range(3))


def extension(rows, path, order):
    a, b, _ = order
    stream = sorted(path, key=lambda i: rows[i][b])
    return sorted(stream, key=lambda i: rows[i][a])


def examine(rows, prices=PRICES):
    arcs = list(lines(rows))
    expected = {order: sorted(range(len(rows)), key=lambda i: tuple(rows[i][d] for d in order))
                for order in ORDERS}
    best = Counter()
    tally = Counter()
    for code in range(1 << len(arcs)):
        tally["subsets"] += 1
        selected = [edge for j, edge in enumerate(arcs) if (code >> j) & 1]
        assigned = {}
        if any(assigned.setdefault(x, d) != d for d, a, b in selected for x in (a, b)):
            continue
        score = sum(prices[d] for d, _, _ in selected)
        two = len(set(assigned.values())) <= 2
        clear = not any(intersects(rows, x, y) for x, y in combinations(selected, 2))
        tally["admitted"] += 1
        best["free"] = max(best["free"], score)
        if two:
            best["pair"] = max(best["pair"], score)
        if two and clear:
            best["safe"] = max(best["safe"], score)
            tally["safe"] += 1
        chains, owner = packing(len(rows), selected)
        linear = topo(chains, owner, arcs)
        if linear is None:
            assert not (two and clear)
            tally["cycle"] += 1
            if two:
                tally["cycle_in_plane"] += 1
        else:
            best["stream"] = max(best["stream"], score)
            if two:
                best["pair_stream"] = max(best["pair_stream"], score)
        for order, want in expected.items():
            if linear is not None:
                assert extension(rows, linear, order) == want
            replay = sorted(chains, key=lambda run: rows[run[0]][order[2]])
            assert extension(rows, sum(replay, []), order) == want
            tally["ordered"] += 1
    assert best["pair"]*3 >= 2*best["free"]
    assert best["safe"]*3 >= best["free"]
    return best, tally


def full(points):
    stats = Counter()
    for code in range(1 << len(points)):
        rows = [p for i, p in enumerate(points) if (code >> i) & 1]
        _, counts = examine(rows)
        stats.update(counts)
        stats["inputs"] += 1
    return dict(sorted(stats.items()))


def cases():
    raw = list(product(range(2), repeat=3))
    print("cube", full(raw))
    print("plane", full([(x, y, 0) for x, y in product(range(3), repeat=2)]))
    skew = raw[1:-1]
    best, tally = examine(skew, (1, 1, 1))
    assert best["free"] == 3 and best["stream"] == 2
    print("skew_rods", dict(best), dict(tally))
    weighted, _ = examine(skew)
    assert weighted["free"] == 11 and weighted["stream"] == 10
    print("skew_grams", dict(weighted))
    cross = [(0, 1, 1), (2, 1, 1), (1, 0, 1), (1, 2, 1), (1, 1, 0), (1, 1, 2)]
    best, _ = examine(cross, (1, 1, 1))
    assert best["safe"] == 1 and best["pair"] == 2 and best["free"] == best["stream"] == 3
    print("empty_center", dict(best))
    sparse = [(x, y, 0) for x, y in [(0, 1), (2, 1), (1, 0), (1, 2), (0, 2), (2, 0)]]
    _, tally = examine(sparse)
    assert tally["cycle_in_plane"] > 0
    print("plane_crossings", dict(tally))


def stripes():
    """Independently cover arbitrary high and low widths, pages and gaps."""
    rng = Random(0x244ECB5D)
    checked = 0
    for trial in range(512):
        widths = [rng.randrange(1, 7) for _ in range(3)]
        cells = defaultdict(list)
        rows = sorted({tuple(rng.randrange(3*x) for x in widths) for _ in range(trial % 80)})
        for row in rows:
            cells[tuple(x//div for x, div in zip(row, widths))].append(row)
        for order in ORDERS:
            a, b, c = order
            active = defaultdict(lambda: defaultdict(list))
            for key in sorted(cells, key=lambda x: tuple(x[j] for j in order)):
                ordered = cells[key]
                size = rng.randrange(1, 6)
                for i in range(0, len(ordered), size):
                    page = ordered[i:i+size]
                    # Any order that respects each axial line suffices.
                    rng_order = rng.choice(ORDERS)
                    page.sort(key=lambda row: tuple(row[j] for j in rng_order))
                    active[key[a]][key[b]].extend(page)
            output = []
            for slab in active.values():
                partial = [row for part in slab.values()
                           for row in sorted(part, key=lambda x: x[b] % widths[b])]
                output.extend(sorted(partial, key=lambda x: x[a] % widths[a]))
            assert output == sorted(rows, key=lambda row: tuple(row[j] for j in order))
            checked += 1
    print("tile_orders", checked)


if __name__ == "__main__":
    cases()
    stripes()
