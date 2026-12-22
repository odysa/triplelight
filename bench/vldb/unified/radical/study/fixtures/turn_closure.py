"""Exact checks of group/line closure and the differing-boundary construction."""

from collections import defaultdict, deque
from itertools import product
from math import inf


def close(gains, touched, price):
    """Residual reachability yields the least maximizing set, including ties."""
    assert price >= 0 and len(gains) == len(touched)
    source, sink = -2, -1
    residual = defaultdict(dict)
    lines = set().union(*touched)
    limit = 1 + sum(max(0, g) for g in gains)

    def edge(i, j, cap):
        residual[i][j] = cap
        residual[j][i] = 0

    for i, weight in enumerate(gains):
        if weight <= 0:
            continue
        edge(source, i, weight)
        for line in sorted(touched[i]):
            edge(i, len(gains) + line, limit)
    for line in sorted(lines):
        edge(len(gains) + line, sink, price)
    flow = 0
    while True:
        pred, queue = {source: None}, deque([source])
        while queue and sink not in pred:
            u = queue.popleft()
            for v, amount in residual[u].items():
                if amount and v not in pred:
                    pred[v] = u
                    queue.append(v)
        if sink not in pred:
            chosen = {i for i in range(len(gains)) if i in pred}
            return limit - 1 - flow, chosen
        path = []
        current = sink
        while current != source:
            u = pred[current]
            path.append((u, current))
            current = u
        change = min(residual[u][v] for u, v in path)
        flow += change
        for u, v in path:
            residual[u][v] -= change
            residual[v][u] += change


def exhaustive(gains, touched, price, cap=inf):
    best, least = -1, None
    for vector in product((0, 1), repeat=len(gains)):
        chosen = {i for i, bit in enumerate(vector) if bit}
        lines = set().union(*(touched[i] for i in chosen))
        if len(lines) > cap:
            continue
        score = sum(gains[i] for i in chosen) - price * len(lines)
        if score > best:
            best, least = score, chosen
        elif score == best:
            least &= chosen
    return best, least


def ordinary():
    shared = [{0}, {0}]
    assert close([96, 96], shared, 144) == (48, {0, 1})
    assert close([72, 72], shared, 144) == (0, set())
    assert close([144, 0], [set(), {0}], 144) == (144, {0})
    # A hard line cap can select an unsupported point.
    disjoint = [{0}, {1, 2}]
    assert exhaustive([1, 3], disjoint, 0, cap=1) == (1, {0})
    for twice in range(8):
        assert close([2, 6], disjoint, twice)[1] != {0}
    count = 0
    changes = 0
    for masks in product(range(4), repeat=3):
        covered = [{i for i in range(2) if mask >> i & 1} for mask in masks]
        for gains in product((-1, 0, 1, 3), repeat=3):
            last = set(range(3))
            for price in (0, 1, 2, 3, 4, 5, 9):
                result = close(gains, covered, price)
                assert result == exhaustive(gains, covered, price)
                assert result[1] <= last
                changes += last != result[1]
                last = result[1]
                count += 1
    print("ordinary", count, "strict_inclusions", changes)

def differing(x, y, a, b):
    """Two dirty-line fees plus each stationary group's private line."""
    return int((x, y, a) != (0, 0, 0)) + int((x, y, a) != (0, 1, 1)) + 2 * (a != b)


def gadget(y, z, aim):
    def value(x, a, b):
        return (3 - x) + differing(x, y, a, aim) + differing(x, z, b, 1-aim) + 4

    score, (x, a, b) = min((value(*bits), bits) for bits in product((0, 1), repeat=3))
    assert (a, b) == (aim, 1-aim)
    assert score == 10 - int((y, z) == (aim, 1-aim))
    return score, x


def slots(vertices, edges):
    """Lay out the incidence on 64-byte lines, then realize every group as a cycle."""
    demands = []
    for e, (u, v) in enumerate(edges):
        for target in (0, 1):
            x = ("x", e, target)
            demands.append([x])
            for j, w in enumerate((u, v)):
                pin = ("pin", e, target, j)
                demands.extend([[x, ("y", w), pin], [pin], [pin]])
    # Width is known only after choosing N. Find the smallest N
    # covering the lines with three whole fields apiece.
    width = next(b for b in range(3, 33) if (1 << b) * b >= 512 * len(demands))
    n = 1 << width
    by_group = defaultdict(list)
    for line, members in enumerate(demands):
        first = (line * 512 + width - 1) // width
        for offset, owner in enumerate(members):
            i = first + offset
            assert (width * i) // 512 == (width * (i+1) - 1) // 512 == line
            by_group[owner].append(i)
    left, right = list(range(n)), list(range(n))
    addresses = {}
    for owner, ring in by_group.items():
        assert len(ring) == (6 if owner[0] == "y" else 3)
        for i, src in enumerate(ring):
            left[src] = ring[(i+1) % len(ring)]
            right[src] = ring[i-1]
        assert all(left[src] != right[src] for src in ring)
        addresses[owner] = {src * width // 512 for src in ring}
    assert sorted(left) == sorted(right) == list(range(n))
    assert len(by_group) == vertices + 6 * len(edges)
    for i in range(n):
        assert n > left[i] >= 0 and right[left[i]] == i
    print("packed", vertices, len(edges), n, width, len(demands), len(by_group))
    return addresses


def crossing(vertices, edges):
    lines = slots(vertices, edges)
    best = inf
    maximum = 0
    tested = 0
    for y in product((0, 1), repeat=vertices):
        state = {("y", i): v for i, v in enumerate(y)}
        score = 0
        for e, (u, v) in enumerate(edges):
            for t in (0, 1):
                part, x = gadget(y[u], y[v], t)
                score += part
                state["x", e, t] = x
                state["pin", e, t, 0] = t
                state["pin", e, t, 1] = 1-t
        start_dirty = set().union(*(lines[k] for k, v in state.items() if v))
        end_dirty = set().union(*(lines[k] for k, v in state.items() if v != (k[0] != "x")))
        unary = sum(3 for k, v in state.items() if k[0] == "x" and v == 0)
        assert score == len(start_dirty) + len(end_dirty) + unary
        cut = sum(y[u] != y[v] for u, v in edges)
        assert score == 20 * len(edges) - cut
        maximum = max(maximum, cut)
        best = min(best, score)
        tested += 1
    assert best == 20 * len(edges) - maximum
    print("boundaries", vertices, tested, maximum, best)


if __name__ == "__main__":
    ordinary()
    crossing(4, [(i, j) for i in range(4) for j in range(i+1, 4)])
    crossing(6, [(i, j) for i in range(3) for j in range(3, 6)])
    crossing(8, [(i, i ^ (1 << d)) for i in range(8) for d in range(3) if not (i >> d) & 1])
    crossing(10, [(i, (i+1) % 5) for i in range(5)] +
             [(5+i, 5+(i+2) % 5) for i in range(5)] + [(i, i+5) for i in range(5)])
