"""Exact rational and small graph checks for the scalar-to-concave gap."""
from collections import Counter, defaultdict, deque
from fractions import Fraction as Q
from itertools import product
from math import isqrt
import json


def roots(q, scale=10**16):
    lo = Q(isqrt(q.numerator * scale**2 // q.denominator), scale)
    return lo, lo if lo * lo == q else lo + Q(1, scale)


def coefficients(r, t):
    return Q(t * (r - 1), (t - 1) * (r - t)), max(Q(t - 1), Q(r - t, t))


def excess_bounds(r, t):
    a, b = coefficients(r, t)
    lo, hi = roots(a / b)
    base = a + 1 / b - 1
    return 1 / (base + 2 * hi), 1 / (base + 2 * lo)


def check_dual():
    tried = 0
    for r in range(3, 8):
        for raw in product((0, 1), repeat=r):
            indices = [k for k, flag in enumerate(raw, 1) if flag]
            if len(indices) < 2:
                continue
            mu = Q(sum(indices), len(indices))
            tent = sum(min((k - 1) / (mu - 1), (r - k) / (r - mu))
                       for k in indices) / len(indices)

            def excess(x):
                chord = 1 + (mu - 1) * (x - 1) / (r - 1)
                gap = Q(sum(min(k, x) for k in indices), len(indices)) - chord
                return gap * (1 - tent) / (chord + gap * tent)

            for t in range(2, r):
                d = excess(t)
                if d:
                    a, b = coefficients(r, t)
                    # Equivalent to d <= D_r(t), compared without radicals.
                    q = 1/d + 1 - a - 1/b
                    assert q >= 0 and q*q >= 4*a/b
                tried += 1
            for t in range(1, r):
                edge = max(excess(t), excess(t + 1))
                for part in (Q(1,3), Q(2,3)):
                    assert excess(t + part) <= edge
                    tried += 1
    return tried


def tree(r, t, K, M, L, pad):
    sources = [f"s{i}" for i in range(t)]
    targets = [f"t{i}" for i in range(r)]
    edges = list(zip("xapqcb", "apqcb"))
    edges += [(s, "x") for s in sources] + [("b", v) for v in targets]
    edges += [("x", f"d{i}") for i in range(K)]
    edges += [(f"m{i}_{j}", v) for i, v in enumerate(targets) for j in range(M)]
    edges += [(f"l{i}", "b") for i in range(L)]
    if pad:
        for i in range(t, r):
            sources.append(f"s{i}")
            path = [sources[-1], *(f"z{i}_{j}" for j in range(5)), "b"]
            edges.extend(zip(path, path[1:]))
    assert len({v for e in edges for v in e}) == len(edges) + 1
    return sources, targets, edges


def bfs(edges, root, goals, reverse, descending):
    graph = defaultdict(list)
    for u, v in edges:
        if reverse:
            u, v = v, u
        graph[u].append(v)
    todo = deque([root])
    depth = {root: 0}
    events = []
    before = crossing = None
    while todo:
        u = todo.popleft()
        previous = None
        for v in sorted(graph[u], reverse=descending):
            events.append((reverse, u, previous))
            previous = v
            if {u, v} == {"p", "q"}:
                before = set(depth)
                crossing = len(events)
            if v not in depth:
                depth[v] = depth[u] + 1
                todo.append(v)
            if all(g in depth for g in goals):
                assert all(depth[g] == 7 for g in goals)
                assert len(set(events)) == len(events)
                return before, events[:crossing] if crossing else [], events
        events.append((reverse, u, previous))
    raise AssertionError("unreachable demand")


def curves(r, t, K, M, L, k):
    f = 2*t + (2*K+5)*min(k, t)
    g = r*(2*M+2) + (2*L+5)*k
    return f, g, f + (r+5)*min(k, t), g + (t+5)*k


def padded_bounds(r, t, K, M, L, k):
    """Crossing lower bounds and completion costs with exactly r roots per role."""
    f, g, fc, gc = curves(r, t, K, M, L, k)
    h = r-t
    return f, g + 3*h*k, fc + 12*h + r*(k-min(k, t)), gc + 11*h*k


def check_graphs():
    count = 0
    for r in range(3, 8):
        for t, budget, descending, pad in product(range(2, r), [(0,0,0), (2,3,4), (5,1,6)],
                                                  [False, True], [False, True]):
            sources, targets, edges = tree(r, t, *budget, pad)
            forward = [bfs(edges, s, targets, False, descending) for s in sources]
            reverse = [bfs(edges, v, sources, True, descending) for v in targets]
            assert all(f[0].isdisjoint(g[0]) for f in forward[:t] for g in reverse)

            def loads(traces, index):
                return Counter(e for trace in traces for e in trace[index]).values()

            hist = (loads(forward[:t], 1), loads(reverse, 1), loads(forward, 2), loads(reverse, 2))
            for k in range(1, r+1):
                predicted = curves(r, t, *budget, k)
                actual = tuple(sum(min(k, m) for m in h) for h in hist)
                if not pad:
                    assert predicted == actual
                else:
                    padded = padded_bounds(r, t, *budget, k)
                    assert padded[0] == actual[0] and padded[2:] == actual[2:]
                    assert padded[1] <= actual[1] <= padded[1] + 2*(r-t)*k
                count += 1
    return count


def finite_bound(r, t, K):
    """Formula evaluation only for large K. No large tree is instantiated."""
    a, b = coefficients(r, t)
    eta = 1 / (1 + roots(a*b)[0])
    u, e = ((1 + eta*(t-1), Q(t)) if t*t >= r else (Q(1), t + eta*(r-t)))
    M = int(K*(r*u-e) / (r*(r-1)))
    L = int(K*(e-u) / (r-1))
    assert M >= 0 and L >= 0

    def costs(k):
        return padded_bounds(r, t, K, M, L, k)

    f, _, _, g_full = costs(t)
    _, g, f_full, _ = costs(1 if t*t >= r else r)
    alpha, beta = Q(f, g_full) - 1, Q(g, f_full) - 1
    assert alpha > 0 and beta > 0
    scalar_upper = max(Q(costs(k)[2], min(costs(k)[:2])) for k in (1,r))
    return (1 + alpha*beta / (alpha+beta)) / scalar_upper


def dec(q):
    d = 10**8
    scaled = (q.numerator*d) // q.denominator
    return f"{scaled//d}.{scaled%d:08d}"


def examples():
    rows = {}
    for r in [3,4,5,6,7,8,9,10,16,27,64,125,1000]:
        bounds = {t: excess_bounds(r,t) for t in range(2,r)}
        t = max(bounds, key=lambda i: bounds[i][0])
        lower, upper = (1 + bounds[t][0], 1 + max(v[1] for v in bounds.values()))
        if r == 3:
            assert lower == upper == Q(9,8)
        if r == 16:
            assert lower == upper == Q(16,11)
        witnessed = finite_bound(r, t, 10**12)
        assert lower - Q(1,10**6) < witnessed <= upper
        assert dec(lower) == dec(upper)
        rows[str(r)] = {"pivot": t, "ratio_floor_8dp": dec(lower),
                        "tree_lower_floor_8dp": dec(witnessed)}
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions must be enabled")
    print(json.dumps({"dual_inequalities": check_dual(), "tree_cap_checks": check_graphs(),
                      "examples": examples()}, sort_keys=True, indent=2))
