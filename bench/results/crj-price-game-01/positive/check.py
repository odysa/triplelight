"""All-positive oriented tree. Independent milestone enumeration, no external packages."""

from itertools import product
from fractions import Fraction as Q
import json

S = (1, 2, 3)
T = (11, 12, 13)


def tree(t):
    edges = [
        (1, 20),
        (2, 20),
        (3, 21),
        (20, 22),
        (21, 23),
        (22, 24),
        (23, 24),
        (24, 25),
        (25, 26),
        (26, 27),
    ]
    edges.extend((20, -1 - i) for i in range(3 * t))
    fresh = 3 * t + 1
    for j, goal in enumerate(T):
        edges.extend([(27, j + 30), (j + 30, goal)])
        edges.extend((-(fresh + i), goal) for i in range(t))
        fresh += t
    edges.extend((-(fresh + i), 27) for i in range(t))
    return edges


def streams(edges, seeds, descending=False):
    index = {}
    ans = []
    adjacency = {}
    for u, v in edges:
        adjacency.setdefault(u, []).append(v)
    for root in seeds:
        queue = [root]
        first = {}
        mask = 0
        scores = [0]
        for u in queue:
            previous = None
            for v in sorted(adjacency.get(u, ()), reverse=descending) + [None]:
                new = 1 << index.setdefault((u, previous), len(index))
                assert not mask & new
                mask |= new
                scores.append(mask)
                if v is not None:
                    first.setdefault(v, len(scores) - 1)
                    if v not in queue:
                        queue.append(v)
                previous = v
        ans.append((first, scores))
    return ans


def cost(a, b, c):
    first = (a | b | c).bit_count()
    second = first + ((a & b) | (a & c) | (b & c)).bit_count()
    return first, second, second + (a & b & c).bit_count()


def bundles(t, descending=False):
    edges = tree(t)
    nodes = {v for pair in edges for v in pair}
    assert len(nodes) == len(edges) + 1 == 17 + 7 * t
    seen = {1}
    arcs = edges + [(v, u) for u, v in edges]
    while extra := {v for u, v in arcs if u in seen} - seen:
        seen.update(extra)
    assert seen == nodes
    f = streams(edges, S, descending)
    r = streams([(b, a) for a, b in edges], T, descending)
    return f, r


def enumerate_costs(f, r, meeting):
    options = []
    for s, (a, mask) in zip(S, f):
        rules = []
        for goal, (b, _) in zip(T, r):
            corners = [(0, b[s]), (a[goal], 0)]
            if meeting:
                corners.extend((a[v], b[v]) for v in a.keys() & b.keys())
            rules.append(corners)
        candidates = []
        for i in sorted({u for rule in rules for u, _ in rule}):
            required = [min(v for u, v in rule if u <= i) for rule in rules]
            candidates.append((mask[i], required))
        options.append(candidates)
    for choice in product(*options):
        left = cost(*(m for m, _ in choice))
        right = cost(*(ms[max(x[1][j] for x in choice)] for j, (_, ms) in enumerate(r)))
        yield tuple(a + b for a, b in zip(left, right))


def frontier(points):
    best = []
    for x in sorted(set(points)):
        if not any(all(a <= b for a, b in zip(y, x)) for y in best):
            best.append(x)
    return best


def formulas(t):
    f_cross = (6 * t + 15, 12 * t + 20, 12 * t + 21)
    f_direct = (6 * t + 29, 12 * t + 48, 12 * t + 63)
    r_cross = (8 * t + 17, 10 * t + 22, 12 * t + 27)
    r_direct = (8 * t + 29, 10 * t + 46, 12 * t + 63)
    return f_cross, f_direct, r_cross, r_direct


def crossing(t, f, r):
    expected = formulas(t)
    fc = cost(*(m[a[25]] for a, m in f))
    rc = cost(*(m[b[24]] for b, m in r))
    fd = cost(*(m[max(a[goal] for goal in T)] for a, m in f))
    rd = cost(*(m[max(b[s] for s in S)] for b, m in r))
    assert (fc, fd, rc, rd) == expected
    for s, (a, _) in zip(S, f):
        for goal, (b, _) in zip(T, r):
            assert a[goal] > a[25] and b[s] > b[24]
            assert not ({x for x in a if a[x] < a[25]} & {y for y in b if b[y] < b[24]})
            assert a[24] < a[25] and b[25] < b[24]


def generated(t, meeting):
    if meeting:
        return [
            (6 * t + 29, 12 * t + 48, 12 * t + 63),
            (7 * t + 28, 13 * t + 45, 13 * t + 58),
            (8 * t + 27, 10 * t + 37, 12 * t + 47),
        ]
    _, fd, _, rd = formulas(t)
    return [fd, rd]


def signatures(first, second):
    return [
        a + tuple(y - x for x, y in zip(a, b, strict=True)) for a, b in zip(first, second, strict=True)
    ]


def check_forms(meeting):
    # Every added leaf block has t identical memberships for every fixed
    # template. Increasing t changes neither the path orders nor the R choice.
    candidates = signatures(*(list(enumerate_costs(*bundles(t), meeting)) for t in [1, 2]))
    basis = signatures(generated(1, meeting), generated(2, meeting))
    assert frontier(candidates) == sorted(basis)
    assert len(candidates) == (13 if meeting else 4) ** 3
    for t in (3, 4, 5, 9, 21):
        actual = list(enumerate_costs(*bundles(t), meeting))
        predicted = [tuple(h[i] + (t - 1) * h[i + 3] for i in range(3)) for h in candidates]
        assert predicted == actual
    return dict(count=len(candidates), anchors=basis)


def verify_ratio(rows, first, last, indices):
    optimum = tuple(map(min, zip(*rows)))
    x = Q(last[0], optimum[0]) - 1
    y = Q(first[indices[1]], optimum[indices[1]]) - 1
    assert min(x, y) >= 0 and x + y > 0
    p = x / (x + y)
    val = 1 + x * y / (x + y)
    upper = max((p * first[j] + (1 - p) * last[j]) / optimum[j] for j in indices)
    lower = min(
        (1 - p) * Q(row[0], optimum[0]) + p * Q(row[indices[1]], optimum[indices[1]]) for row in rows
    )
    assert lower == upper == val
    return val


def sample(t, meeting):
    f, r = bundles(t)
    crossing(t, f, r)
    rows = frontier(enumerate_costs(f, r, meeting))
    basis = generated(t, meeting)
    assert rows == frontier(basis)
    if meeting:
        assert all(x + z <= 2 * y for x, y, z in zip(*basis))
        a, b, c = Q(2 * t - 2, 6 * t + 29), Q(16, 12 * t + 47), Q(2 * t + 11, 10 * t + 37)
        assert c > b
        target = 1 + a * b / (a + b), 1 + a * c / (a + c)
    else:
        target = Q(1), 1 + Q(2 * t * (t + 1), 16 * t * t + 81 * t + 29)
    # Include dominated basis points in the algebra check when t=1.
    scalar = verify_ratio(basis, basis[0], basis[-1], [0, 2])
    general = verify_ratio(basis, basis[0], basis[-1], [0, 1, 2])
    assert (scalar, general) == target
    assert (scalar < general) == (not meeting or t > 1)
    assert general * 8 <= scalar * 9
    return dict(frontier=rows, scalar=str(scalar), common=str(general), gap=str(general / scalar))


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    cases = []
    for t in (1, 2, 3, 4, 5, 10, 32, 100):
        f, r = bundles(t, True)
        crossing(t, f, r)
        assert frontier(enumerate_costs(f, r, False)) == generated(t, False)
        lo, fd, rr, rd = formulas(t)
        assert min(sum(x[:2]) for x in (lo, rr)) == 18 * t + 35
        assert fd[0] + rd[1] == 16 * t + 75
        cases.append(
            dict(
                t=t,
                vertices=17 + 7 * t,
                crossing_and_direct=formulas(t),
                paired=sample(t, False),
                meeting=sample(t, True),
            )
        )
    print(
        json.dumps(
            dict(paired=check_forms(False), meeting=check_forms(True), samples=cases),
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
