"""Small offline checks for the stable hierarchy and front-memo theorems.

Keys are positions in a tuple of routes, so A is range(n). A cache has a
unique integer name in the whole hierarchy. A scan is a tuple of distinct
keys and each output entry is the number of levels missed by one key.
"""
from collections import Counter
from itertools import combinations, combinations_with_replacement, product
from pathlib import Path
from sys import argv, path

path.insert(0, str(Path(__file__).resolve().parent))
from forest import first_failure

STABLE = ("fifo", "lru", "clock")


def check(condition, *detail):
    if not condition:
        raise AssertionError(detail)


def subsets(seq):
    for bits in range(1 << len(seq)):
        yield tuple(x for i, x in enumerate(seq) if bits & (1 << i))


class Cache:
    """Use physical CLOCK slots. FIFO, LRU and memo use oldest first."""

    def __init__(self, capacity, kind):
        self.capacity = capacity
        self.kind = kind
        self.slots = []
        self.bits = [False] * capacity
        self.hand = 0

    def miss(self, x):
        a = self.slots
        if self.kind == "clock":
            if x in a:
                self.bits[a.index(x)] = True
                return False
            i = self.hand
            while self.bits[i]:
                self.bits[i] = False
                i = (i + 1) % self.capacity
            if i == len(a):
                a.append(x)
            else:
                a[i] = x
            self.bits[i] = True
            self.hand = (i + 1) % self.capacity
            return True
        if x in a:
            if self.kind == "memo":
                i = a.index(x)
                a[-1], a[i] = a[i], a[-1]
            elif self.kind == "lru":
                a.remove(x)
                a.append(x)
            else:
                check(self.kind == "fifo")
            return False
        if len(a) == self.capacity:
            a.pop(0)
        a.append(x)
        return True


def trace(routes, caps, kinds, prep, scans):
    caches = [Cache(c, k) for c, k in zip(caps, kinds, strict=True)]
    rows = []
    for ids in (prep, *scans):
        depth = [0] * len(routes)
        for x in ids:
            for node in routes[x]:
                if not caches[node].miss(x):
                    break
                depth[x] += 1
        rows.append(tuple(depth))
    return tuple(rows[1:])


def holds(control, filtered, f, levels, start=1):
    """Compare tail counts at every counted level by sorted miss depths."""
    for x, (a, b) in enumerate(zip(zip(*control), zip(*filtered), strict=True)):
        # Replacing the first depth by the maximum adds exactly one
        # allowance where the omitted key avoided a first-pass miss.
        if x not in f:
            a = (levels, *a[1:])
        for u, v in zip(sorted(a), sorted(b), strict=True):
            if v >= start and v > u:
                return False
    return True


def predicted(routes, caps, b):
    """Check the rank and recurrent tests using full projections alone."""
    t = Counter(node for x in b for node in routes[x])
    later = Counter()
    later_other = Counter()
    exposed = set()
    pos = {}
    for x in reversed(range(len(routes))):
        for node in routes[x]:
            if x not in b:
                later_other[node] += 1
            else:
                if t[node] + later_other[node] > caps[node]:
                    exposed.add((x, node))
                pos[x, node] = max(0, caps[node] - later[node])
            later[node] += 1
    first = [0] * len(routes)
    recur = [0] * len(routes)
    ranks = Counter()
    repeat = Counter()
    ok = True
    for x in b:
        for node in routes[x]:
            if (x, node) not in exposed:
                break
            first[x] += 1
            ranks[node] += 1
            if pos[x, node] >= ranks[node]:
                ok = False
        for node in routes[x]:
            if t[node] <= caps[node]:
                break
            recur[x] += 1
            repeat[node] += 1
    ok &= all(count > caps[node] for node, count in repeat.items())
    return ok, (tuple(first), tuple(recur), tuple(recur))


def split(catalogue, caps, d, r, aux):
    """Return the actual key order and sizes of Y,X,Z for a witness."""
    v = r[d]
    y = tuple(s for s in aux if s[d] == v)
    z = tuple(s for s in aux if s[d] != v)
    x = (r,) * caps[v]
    check(y and set(aux) <= set(catalogue))
    return d, y + x + z, len(y), len(x)


def search_multisets(catalogue, caps):
    """Look for a shallowest witness by filling one deficit at a time."""
    def complete(aux):
        loads = Counter(u for s in aux for u in s[:d])
        for s in aux:
            if s[d] == v and not any(
                u != w and loads[w] <= caps[w]
                for u, w in zip(r[:d], s[:d], strict=True)
            ):
                return None  # Adding further keys cannot restore this property.
        for i, u in enumerate(r[:d]):
            if caps[v] + loads[u] <= caps[u]:
                for s in catalogue:
                    if s[i] == u:
                        answer = complete(aux + (s,))
                        if answer is not None:
                            return answer
                return None
        return split(catalogue, caps, d, r, aux)

    for d in range(1, len(catalogue[0])):
        for r in catalogue:
            v = r[d]
            for seed in catalogue:
                if seed[d] == v and seed[:d] != r[:d]:
                    answer = complete((seed,))
                    if answer is not None:
                        return answer
    return None


def brute_depth(catalogue, caps):
    """Direct multiset test for tiny catalogues, independent of DFS."""
    for d in range(1, len(catalogue[0])):
        for r in catalogue:
            v = r[d]
            required = [max(0, caps[u] + 1 - caps[v]) for u in r[:d]]
            for count in range(1, 2 + sum(required)):
                for h in combinations_with_replacement(catalogue, count):
                    y = [s for s in h if s[d] == v]
                    if not y:
                        continue
                    if any(sum(u in s for s in h) < k
                           for u, k in zip(r[:d], required, strict=True)):
                        continue
                    if all(any(w not in r and sum(w in a for a in h) <= caps[w]
                               for w in s[:d]) for s in y):
                        return d
    return None


def replay_witness(caps, result, memo=False):
    d, paths, hidden, width = result
    a = tuple(range(len(paths)))
    b = a[:hidden + width]
    for name in STABLE:
        kinds = (name,) * len(caps)
        if memo:
            kinds = ("memo", *kinds[1:])
        (control,) = trace(paths, caps, kinds, a, (b,))
        (filtered,) = trace(paths, caps, kinds, a[1:], (b,))
        check(control[0] < d and filtered[0] > d, result)
        check(all(depth <= d for depth in control), result)
        check(sum(depth > d for depth in filtered) == width + 1, result)
        check(all(control[x] == d and filtered[x] > d
                  for x in b[hidden:]), caps, result, control, filtered)
        check(all(u <= v for u, v in zip(control, filtered)), result)


def search(catalogue, caps):
    direct = search_multisets(catalogue, caps)
    fast = first_failure(catalogue, caps)
    expected = direct[0] + 1 if direct else None
    check((fast.level if fast else None) == expected, catalogue, caps, fast, direct)
    if fast:
        d = fast.level - 1
        r = catalogue[fast.route]
        q = caps[r[d]]
        h = tuple(catalogue[i] for i, count in fast.auxiliary for _ in range(count))
        check(fast.cache == r[d] and fast.threshold < q)
        check(len(h) <= 1 + sum(max(0, caps[node]-q+1) for node in r[:d]))
        loads = Counter(u for s in h for u in s[:d])
        check(all(q + loads[u] > caps[u] for u in r[:d]))
        for s in h:
            if s[d] == r[d]:
                check(any(u not in r and loads[u] <= caps[u] for u in s[:d]),
                      catalogue, caps, fast)
        return split(catalogue, caps, d, r, h)
    return None


def check_deeper():
    total = bad = late = 0
    d = 4
    all_routes = tuple(product(*[(2*i, 2*i+1) for i in range(d)]))
    for tail in combinations(all_routes[1:], 2):
        paths = (all_routes[0], *tail)
        present = {node for route in paths for node in route}
        for caps in product(*[(1, 2) if i in present else (1,) for i in range(2*d)]):
            total += 1
            result = search(paths, caps)
            if result:
                bad += 1
                if result[0] == d-1:
                    late += 1
                    replay_witness(caps, result)
    check(total == bad)
    print("deeper catalogues", total, "unsafe", bad, "last-level witnesses", late)


def crossing(paths):
    for d in range(1, len(paths[0])):
        for route in paths:
            other = any(s[d] == route[d] and s[:d] != route[:d] for s in paths)
            split_here = any(s[d] != route[d] and s[:d] == route[:d] for s in paths)
            if other and split_here:
                return True
    return False


def check_forest(extended):
    # Each possible partition of three labelled routes at a layer.
    columns = ((0, 0, 0), (0, 1, 1), (0, 1, 0), (0, 0, 1), (0, 1, 2))
    total = safe = last = 0
    for depth in range(4, 6 if extended else 5):
        for layers in product(columns, repeat=depth):
            paths = tuple(tuple(3*i+x for i, x in enumerate(row)) for row in zip(*layers))
            if len(set(paths)) < 3:
                continue
            impossible = crossing(paths)
            for seed in range(5):
                caps = tuple((1 if seed == 0 else 1 + (node*seed+seed//2) % 3)
                             for node in range(3*depth))
                total += 1
                result = search(paths, caps)
                if impossible or len(set(caps)) == 1:
                    check(impossible == (result is not None), paths, caps)
                if result is None:
                    safe += 1
                elif result[0] == depth-1:
                    last += 1
                    replay_witness(caps, result)
    print("variable histories", total, "safe", safe, "last-level witnesses", last)

    # Two safe merges followed by a new merge or a further split.
    paths = ((0, 3, 4, 6), (1, 3, 4, 7), (2, 3, 5, 6))
    caps = (3, 3, 3, 2, 2, 1, 3, 1)
    check(search(paths, caps) is None)
    larger = (*caps[:6], 4, 1)
    bad = search(paths, larger)
    check(bad and bad[0] == 3)
    replay_witness(larger, bad)

    # Contributions across two splits add to 7 on the cheapest path.
    paths = ((0, 1, 3, 6), (0, 1, 4, 6), (0, 2, 5, 6))
    caps = (15, 8, 3, 1, 2, 2, 7)
    check(first_failure(paths, caps) is None)
    larger = (*caps[:-1], 8)
    bad = first_failure(paths, larger)
    check(bad and bad.threshold == 7 and bad.level == 4)
    h = tuple(paths[i] for i, n in bad.auxiliary for _ in range(n))
    replay_witness(larger, split(paths, larger, 3, paths[bad.route], h))

    # A mixed trunk supplies no term. Huge capacities remain compressed.
    paths = ((0, 1, 3, 6), (0, 1, 4, 6), (0, 2, 5, 7))
    huge = 2**120
    caps = (huge, 5, 40, 2, 1, 2, 3, 1)
    check(first_failure(paths, caps) is None)
    bad = first_failure(paths, (*caps[:6], 4, 1))
    check(bad and bad.threshold == 3 and bad.level == 4)
    check(huge-4 < sum(n for _, n in bad.auxiliary) <= huge+3)
    print("successive merges, additive threshold and 121-bit capacities passed")


def check_topologies(extended):
    total = bad = 0
    for paths in subsets(tuple(product((0, 1), (2, 3)))):
        if not paths:
            continue
        for caps in product((1, 2, 3), repeat=4):
            total += 1
            result = search(paths, caps)
            unsafe = any(
                (1 - u, v) in paths and (caps[u] < caps[v] or (u, 5-v) in paths)
                for u, v in paths
            )
            check((result is not None) == unsafe, paths, caps)
            if result:
                bad += 1
                replay_witness(caps, result)
    print("two levels", total, "unsafe", bad)

    paths = tuple((0, i, 4) for i in (1, 2, 3))
    total = bad = memo = 0
    for h in range(1, 9):
        for middle in product((1, 2, 3), repeat=3):
            for q in range(1, 5):
                total += 1
                caps = (h, *middle, q)
                result = search(paths, caps)
                unsafe = any(p < q and h < q + sum(middle) - p for p in middle)
                check((result is not None) == unsafe, caps, result)
                if result:
                    bad += 1
                    replay_witness(caps, result)
                    if min(middle) >= h - 1:
                        memo += 1
                        replay_witness(caps, result, memo=True)
    print("three-branch merge", total, "unsafe", bad, "memo witnesses", memo)

    total = brute = 0
    depths = [0, 0, 0]
    for paths in subsets(tuple(product((0, 1), (2, 3), (4, 5)))):
        if not paths:
            continue
        for caps in product((1, 2), repeat=6):
            total += 1
            result = search(paths, caps)
            d = result[0] if result else None
            depths[d or 0] += 1
            if len(paths) <= (3 if extended else 2):
                brute += 1
                check(brute_depth(paths, caps) == d, paths, caps)
            if result:
                replay_witness(caps, result)
    print("three binary levels", total, "safe", depths[0],
          "first failures at levels 2 and 3", *depths[1:], "brute cross-checks", brute)


def binary_layers(n, offset):
    """Label caches by the order of first use. Assign 1 or 2 slots to each."""
    for suffix in product((0, 1), repeat=n-1):
        for sizes in product((1, 2), repeat=2 if 1 in suffix else 1):
            yield (offset, *(offset + u for u in suffix)), sizes + (1,) * (2 - len(sizes))


def check_stable(extended):
    configurations = inputs = certified = trials = violations = 0
    mixed = ("clock", "fifo", "lru", "clock", "fifo", "lru")
    for n in (1, 2, 3):
        a = tuple(range(n))
        subsets_a = tuple(subsets(a))
        for layers in product(*(binary_layers(n, i) for i in (0, 2, 4))):
            configurations += 1
            routes = tuple(zip(*(cols for cols, _ in layers)))
            caps = sum((sizes for _, sizes in layers), ())
            safe = search(tuple(sorted(set(routes))), caps) is None
            kinds = [mixed]
            if extended:
                kinds.extend((name,) * len(caps) for name in STABLE)
            for b in subsets_a:
                inputs += 1
                ok, prediction = predicted(routes, caps, b)
                check(ok or not safe, routes, caps, b)
                certified += ok
                for choice in kinds:
                    scans = (b,) * 3
                    control = trace(routes, caps, choice, a, scans)
                    check(ok == (control == prediction), routes, caps, b, control)
                    for f in subsets_a:
                        filtered = trace(routes, caps, choice, f, scans)
                        allowed = holds(control, filtered, f, 3)
                        check(allowed or not ok, routes, caps, b, f)
                        trials += 1
                        violations += not allowed
                        if b and b[0] == 0 and f == a[1:]:
                            check(all(x <= y for x, y in zip(control[0], filtered[0])),
                                  routes, caps, b)
                        if ok and extended:
                            other = (b[::-1], b[1::2] + b[::2], b[::-1])
                            perm = trace(routes, caps, choice, f, other)
                            check(holds(control, perm, f, 3), routes, caps, b, f)
    print("ordered stable", configurations, "configurations", inputs, "controls",
          certified, "saturated", trials, "pairs", violations, "violations outside saturation")


def check_memo(extended):
    trials = 0
    kinds = ("memo", "clock", "lru", "clock", "fifo", "lru", "clock")
    for n in range(1, 7 if extended else 6):
        a = tuple(range(n))
        binary = tuple((0, 1+x%2, 3+x%4) for x in a)
        merged = tuple((0, 1+x%2, 3) for x in a)
        for h in range(1, 6):
            k = max(1, h-1)
            for routes, caps, start in (
                (binary, (h, k, k+1, 1, 3, 1, 2), 2),
                (binary, (h, 1, 1, k+1, k, k, k), 3),
                (merged, (h, k, k+1, 1), 2),
            ):
                choice = kinds[:len(caps)]
                for b in subsets(a):
                    scans = (b,) * 3
                    control = trace(routes, caps, choice, a, scans)
                    stable = trace(routes, caps, ("lru", *choice[1:]), a, scans)
                    check(stable == control, routes, caps, b)
                    baseline = ((control[0], (0,)*n, (0,)*n)
                                if len(b) <= h else control)
                    first = start if len(b) <= h else 2
                    for f in subsets(a):
                        filtered = trace(routes, caps, choice, f, scans)
                        check(holds(control, filtered, f, 3, first), routes, caps, b, f)
                        other = (b[::-1], b[1::2] + b[::2], b[::-1])
                        perm = trace(routes, caps, choice, f, other)
                        check(holds(baseline, perm, f, 3, first), routes, caps, b, f)
                        trials += 1
    print("memo ordered and reordered continuations", trials, "each")


def check_sharp_and_failures():
    def count(rows):
        return sum(row.count(2) for row in rows)

    examples = 0
    for h in range(3, 16):
        for k in range(1, h-1):
            for name in STABLE:
                for split_z in (False, True):
                    cases = [
                        (tuple(range(h+k)), (0, *range(h-1, h+k)),
                         (*range(h-1), h+k-1), h+k-1, 1)
                    ]
                    if k >= 2:
                        cases.append((tuple(range(h+1)), (0, h-k, h-1, h),
                                      tuple(range(h)), h-k, 2))
                    for a, b, f, x, passes in cases:
                        routes = tuple((0, 2 if split_z and i == 0 else 1) for i in a)
                        caps = (h, k, k)
                        kinds = ("memo", name, name)
                        before = trace(routes, caps, kinds, a, (b,) * passes)
                        after = trace(routes, caps, kinds, f, (b,) * passes)
                        check(all(row[x] < 2 for row in before) and after[-1][x] == 2)
                        check(not holds(before, after, f, 2, start=2))
                        check(count(after) - count(before) == len(a)-len(f)+split_z)
                        examples += 1
    print("sharp memo cases", examples)

    for name in STABLE:
        def final(paths, caps, b, drop, passes=1):
            a = tuple(range(len(paths)))
            scans = (b,) * passes
            f = tuple(x for x in a if x != drop)
            return tuple(tuple(row.count(len(paths[0])) for row in
                               trace(paths, caps, (name,)*len(caps), prep, scans))
                         for prep in (a, f))

        paths = ((0, 2), (1, 2), (1, 3))
        check(final(paths, (1, 1, 1, 1), (0, 1), 0) == ((0,), (2,)))
        # Removing the filler breaks this unit-capacity counterexample.
        check(final(paths[:2], (1, 1, 1, 1), (0, 1), 0) == ((0,), (1,)))
        paths = ((0, 2), (0, 2), (1, 2), (1, 2))
        check(final(paths, (1, 2, 2), (0, 1, 2), 2, 2) == ((2, 0), (3, 2)))
        # A control can match the table for two passes and diverge on the third.
        paths = ((0, 2), (0, 2), (1, 2), (1, 2), (1, 2))
        caps, b = (1, 2, 2), (0, 1, 2)
        ok, projection = predicted(paths, caps, b)
        control = trace(paths, caps, (name,) * 3, tuple(range(5)), (b,) * 3)
        check(not ok and control[:2] == projection[:2] and control[2] != projection[2])
        check(tuple(row.count(2) for row in control) == (3, 2, 0))
        paths = ((0, 2, 3), (1, 2, 3), (1, 2, 3))
        check(final(paths, (1, 1, 1, 2), (0, 1, 2), 0) == ((0,), (3,)))
        paths = ((0, 1, 3),)*3 + ((0, 2, 3),)*2
        small, large = (4, 1, 1, 2), (4, 3, 1, 2)
        check(first_failure(paths, small) is None)
        check(final(paths, small, tuple(range(5)), 0) == ((5,), (5,)))
        bad = first_failure((paths[0], paths[-1]), large)
        check(tuple(bad) == (3, 3, 1, 1, ((0, 3),)))
        check(final(paths, large, tuple(range(5)), 0) == ((0,), (3,)))
    print("unit split, negative control, prefix, third pass, adjacency and capacity examples passed")


def main():
    if argv[1:] not in ([], ["--extended"]):
        raise SystemExit("usage: verify.py [--extended]")
    extended = bool(argv[1:])
    check_sharp_and_failures()
    check_topologies(extended)
    check_deeper()
    check_forest(extended)
    check_stable(extended)
    check_memo(extended)


if __name__ == "__main__":
    main()
