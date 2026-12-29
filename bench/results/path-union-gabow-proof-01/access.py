"""Exact logical and individual arm probes on small ordered successor instances."""

from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import pairwise, product
from math import isqrt

from checks import check, closure, sparse
from pathbits import Meter, candidates, run


def outgoing(edges, reverse=False):
    rows = defaultdict(list)
    for x, y in edges:
        if reverse:
            x, y = y, x
        rows[x].append(y)
    return {x: tuple(sorted(row)) for x, row in rows.items()}


def fan_counts(n, arm, swapped):
    assert n >= 3 and arm in ("G", "K")
    calls = 3 * n - 4 if arm == "G" else n * (n + 1) // 2
    first = 1 + ((n - 3) * (n - 2) // 2 if arm == "K" else 0) if swapped else n - 2
    return calls, first, 2 * calls - first


def fan_test():
    for n in (3, 4, 8, 16, 32, 64, 128):
        p = {0: tuple(range(1, n))}
        q = {1: (0,)}
        q.update({i: tuple(range(1, i)) for i in range(2, n)})
        for swapped in (False, True):
            arms = (q, p) if swapped else (p, q)
            check(arms)
            g = []
            m = Meter()
            ids, _ = run(arms, meter=m, trace=g)
            assert ids == tuple(range(n)) and m.high == n and m.depth == 2
            for arm, trace in (("K", sparse(arms)[-1]), ("G", g)):
                calls = [t[-1] for t in trace]
                assert (len(calls), calls.count(1), sum(calls)) == fan_counts(
                    n, arm, swapped
                )
    return {
        n: {
            key: [fan_counts(n, key, b)[2] for b in (False, True)] for key in ("K", "G")
        }
        for n in (32, 128, 512, 1024)
    }


def separation_counts(n, b, k):
    a = n - b
    g = n + a + 1
    old = 4 + a * (n - 1) + (b - 2) * (2 * n - b - 3) // 2
    return {arm: (s, k * s - (k - 1) * a) for arm, s in (("K", old), ("G", g))}


def separation():
    """Check both sides of the transition from a forward chain to a dense suffix."""
    cases = 0
    for n in (3, 4, 6, 9, 12, 16, 32):
        for b in range(2, n):
            short = {0: (2,), **{i: (i + 1,) for i in range(b, n - 1)}}
            last = {0: (1, 2), 1: (0,)}
            for i in range(2, n):
                last[i] = tuple(range(i + 1 if i < b else 1, n))
            for k in (1, 2, 3, 8):
                arms = (short,) * (k - 1) + (last,)
                check(arms)
                g = []
                assert run(arms, trace=g)[0] == tuple(range(n))
                want = separation_counts(n, b, k)
                for arm, trace in (("K", sparse(arms)[-1]), ("G", g)):
                    assert (len(trace), sum(row[-1] for row in trace)) == want[arm]
                cases += 1
    # Large formula examples only. Floor the limiting switch rank exactly.
    n = 1024
    examples = []
    for k in range(1, 9):
        b = n * (k + 1) - 1 - isqrt(n * n * ((k + 1) ** 2 - 2) - 1)
        examples.append(dict(n=n, b=b, k=k, **separation_counts(n, b, k)))
    return dict(simulated=cases, formula_examples=examples)


def extrema():
    tests = 0
    for n in (1, 2, 3, 4, 8, 17, 32, 65):
        # Even candidates, one noncandidate sink in each gap and one after the last.
        gaps = {2 * x: tuple(range(1, 2 * n, 2)) for x in range(n)}
        order = [0] if n == 1 else [0, 2 * n - 2, *range(2, 2 * n - 2, 2)]
        chain = {-1: (0,), **{x: (y,) for x, y in pairwise(order)}}
        combined = {
            x: tuple(sorted(gaps.get(x, ()) + chain.get(x, ())))
            for x in set(gaps) | set(chain)
        }
        descending = {x: (x - 1,) for x in range(n + 1)}
        for k in (1, 2, 3, 8):
            assert check((descending,) * k) == (n, n)
            arms = (gaps,) * (k - 1) + (chain,) if k > 1 else (combined,)
            assert candidates(arms) == sorted(order)
            assert check(arms) == (n * n, n * n)
            trace = []
            assert run(arms, trace=trace) == ((), ())
            bounds = defaultdict(list)
            for x, bound, _, probes in trace:
                assert probes == k
                bounds[x].append(bound)
            assert set(bounds) == set(order)
            assert all(row == sorted(order) for row in bounds.values())
            tests += 1
    return tests


def layers(t, order, guards=False):
    """Only the forward and reverse list orders vary between labellings."""
    if order == "interleaved":
        letters = "BD" + ("!" if guards else "")
        second = "CA" + ("?" if guards else "")
        sequence = (
            (letters * t)[:-1] + (second * t)[:-1]
            if guards
            else letters * t + second * t
        )
    else:
        assert not guards and order in ("ABCD", "DCBA")
        sequence = "".join(x * t for x in order)
    vertices = defaultdict(list)
    for i, label in enumerate(sequence, 1):
        vertices[label].append(i)
    core = set()
    for src, dest in pairwise("ABCD"):
        core.update(product(vertices[src], vertices[dest]))
    for x in "AC":
        core.update(product(vertices[x], vertices["!"]))
    for x in "BD":
        core.update(product(vertices["?"], vertices[x]))
    outer = {(0, x) for x in vertices["A"]}
    outer.update((x, len(sequence) + 1) for x in vertices["D"])
    return vertices, core, outer


def directions():
    results = []
    for t in (1, 2, 3, 4, 8, 16, 32):
        expected = (2 * t * t + 4 * t - 1, 4 * t)
        for name, want in (
            ("ABCD", expected),
            ("DCBA", expected[::-1]),
            ("interleaved", (2 * t * t + 4 * t, 2 * t * t + 3 * t - 1)),
        ):
            _, core, outer = layers(t, name)
            totals = []
            for reverse in (False, True):
                arms = tuple(outgoing(edges, reverse) for edges in (core, outer))
                assert len(candidates(arms)) == 4 * t
                assert closure(arms) == ((), ())
                g, k = check(arms)
                assert g == k
                totals.append(g)
            assert tuple(totals) == want, (name, t, totals)
            if t in (1, 8, 32):
                results.append(
                    dict(t=t, labels=name, forward=totals[0], reverse=totals[1])
                )
    return results


def response(row, start):
    j = bisect_left(row, start)
    return row[j] if j < len(row) else None


def indistinguishable():
    """Compare every changed list on every bound, with and without separators."""
    totals = Counter()
    for t in range(1, 9):
        for guard in (True, False):
            vertices, core, outer = layers(t, "interleaved", guard)
            q = outgoing(outer)
            p = outgoing(core)
            ids = candidates((p, q))
            assert len(ids) == 4 * t and closure((p, q)) == ((), ())
            base = [p, outgoing(core, True)]
            changes = Counter()
            for i, j in product(range(t), repeat=2):
                a, b, c, d = (vertices[x][j if x in "AC" else i] for x in "ABCD")
                trial = core - {(a, b), (c, d)} | {(a, d), (c, b)}
                arms = outgoing(trial), q
                assert candidates(arms) == ids and closure(arms)[0] == (b, c)
                assert response(p[a], b) == b and response(arms[0][a], b) != b
                for direction in (0, 1):
                    rows = outgoing(trial, bool(direction))
                    assert base[direction].keys() == rows.keys()
                    for x, old in base[direction].items():
                        assert len(old) == len(rows[x])
                        if rows[x] == old:
                            continue
                        for start in range(6 * t + 1):
                            if response(old, start) != response(rows[x], start):
                                changes[direction, x, start] += 1
                totals["guarded_alternatives" if guard else "bare_alternatives"] += 1
            for direction in (0, 1):
                peak = max(v for key, v in changes.items() if key[0] == direction)
                assert peak == (1 if guard else min(2, t))
                key = ("guarded" if guard else "bare") + (
                    "_reverse" if direction else "_forward"
                )
                totals[key] = max(totals[key], peak)
    return dict(totals)


def verify():
    return dict(
        fan_arm_calls=fan_test(),
        asymptotic_separation=separation(),
        paired_extrema=extrema(),
        directional_union_calls=directions(),
        distinguishability=indistinguishable(),
    )
