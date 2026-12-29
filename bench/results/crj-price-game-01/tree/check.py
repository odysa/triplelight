"""Exhaustive retained-prefix check on a small strict separation, standard library only."""

from collections import Counter
from fractions import Fraction as Q
from itertools import product
import json

S = (1, 2, 3)
T = (11, 12, 13)


def fixture(name):
    if name == "disconnected":
        arcs = [(1, 4), (2, 4), (4, 5), (5, 6), (3, 7), (7, 8), (9, 10)]
        for t in T:
            arcs.extend([(10, t + 10), (t + 10, t)])
        return arcs, set()
    # 9 points at 10. The latter fans out to 1, 3 and an auxiliary predecessor of 12.
    arcs = [(9, 10), (10, 1), (10, 3), (10, 7), (7, 12), (3, 13), (1, 4), (2, 4), (4, 5), (5, 6)]
    arcs.extend([(1, 11)] if name == "tree" else [(1, 0), (0, 11)])
    return arcs, {(1, 11), (3, 13)}


def bfs(edges, role, seed):
    queue, seen = [seed], set()
    masks, cells = [0], set()
    for v in queue:
        prev = None
        for w in sorted(y for x, y in edges if x == v) + [None]:
            cell = (role, v, prev)
            assert cell not in cells
            cells.add(cell)
            if w is not None:
                seen.add(w)
                if w not in queue:
                    queue.append(w)
            masks.append(sum(1 << x for x in seen))
            prev = w
    assert len(cells) + 1 == len(masks)
    # Keep positions in event order for independent multiplicity checks.
    ordered = []
    for v in queue:
        neighbors = sorted(y for x, y in edges if x == v)
        ordered.extend((role, v, x) for x in [None] + neighbors)
    assert set(ordered) == cells
    return ordered, masks


def charges(streams, lengths):
    usage = Counter(c for (seq, _), n in zip(streams, lengths, strict=True) for c in seq[:n])
    assert max(usage.values()) <= 3
    return tuple(sum(min(k, m) for m in usage.values()) for k in (1, 2, 3))


def inspect(name, transpose, meeting):
    edges, positive = fixture(name)
    sources, targets = S, T
    if transpose:
        edges = [(v, u) for u, v in edges]
        sources, targets = T, S
        positive = {(t, s) for s, t in positive}
    vertices = {x for pair in edges for x in pair}
    if name != "disconnected":
        reached = {sources[0]}
        adjacent = edges + [(b, a) for a, b in edges]
        while extra := {v for u, v in adjacent if u in reached} - reached:
            reached.update(extra)
        assert reached == vertices and len(edges) == len(vertices) - 1
    forward = [bfs(edges, "f", s) for s in sources]
    reverse = [bfs([(b, a) for a, b in edges], "r", t) for t in targets]
    streams = forward + reverse
    visible = {
        (v, w) if role == "f" else (w, v) for seq, _ in streams for role, v, w in seq if w is not None
    }
    assert visible == set(edges)
    conditions = []
    genuine = False
    for i, s in enumerate(sources):
        for j, t in enumerate(targets):
            f, r = forward[i][1], reverse[j][1]
            assert bool(f[-1] >> t & 1) == bool(r[-1] >> s & 1) == ((s, t) in positive)
            table = []
            for x, a in enumerate(f):
                row = []
                for y, b in enumerate(r):
                    single = x == len(f) - 1 or y == len(r) - 1 or bool(a >> t & 1) or bool(b >> s & 1)
                    if x == y == 1 and not single and a & b:
                        genuine = True
                    row.append(single or (meeting and bool(a & b)))
                table.append(row)
            conditions.append((i, j + 3, table))
    assert genuine == (name == "interior")
    work = ok = 0
    feasible = set()
    for lengths in product(*(range(len(seq) + 1) for seq, _ in streams)):
        work += 1
        if all(table[lengths[i]][lengths[j]] for i, j, table in conditions):
            feasible.add(charges(streams, lengths))
            ok += 1
    k = int(name == "interior") * 2
    f = (14 + k, 19 + k, 19 + k)
    r = (15 + k, 18 + k, 21 + k)
    assert f in feasible and r in feasible
    assert all(any(all(a <= b for a, b in zip(x, y)) for x in (f, r)) for y in feasible)
    opt = tuple(map(min, zip(*feasible)))
    assert (f[0], f[2]) == (opt[0], opt[2])
    weighted = min(2 * y + z for _, y, z in feasible)
    lower = Q(weighted, 2 * opt[1] + opt[2])
    p = Q(2 * opt[1], 2 * opt[1] + opt[2])
    upper = max((p * a + (1 - p) * b) / c for a, b, c in zip(f, r, opt))
    assert lower == upper == Q(57 + 3 * k, 55 + 3 * k) > 1
    return dict(
        vertices=len(vertices),
        edges=len(edges),
        positive=len(positive),
        vectors=work,
        feasible=ok,
        frontier=[f, r],
        endpoint_ratio=1,
        common_ratio=str(lower),
        f_weight=str(p),
    )


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    output = {}
    for name in ("disconnected", "tree", "interior"):
        rows = {}
        for transpose, meeting in product([False, True], repeat=2):
            row = inspect(name, transpose, meeting)
            key = "meeting" if meeting else "paired"
            assert rows.setdefault(key, row) == row
        output[name] = rows
    print(json.dumps(output, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
