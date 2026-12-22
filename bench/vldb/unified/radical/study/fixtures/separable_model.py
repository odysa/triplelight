"""Check online separable segmentation against all binary split choices."""
from collections import Counter
from itertools import combinations, permutations, product
from math import comb
from operator import itemgetter


ALL = (1 << 64) - 1
AXES = range(3)
ORDERS = tuple(permutations(AXES))
MONOTONE = (1, 1, 1)
UNBOUND = (((-1, -1),)*3, ((ALL+1, -1),)*3)


def relation(x, y):
    assert x < y
    changes = tuple((b > a) - (b < a) for a, b in zip(x, y))
    return changes if -1 in changes else MONOTONE


def leaf(rows, index):
    ids = tuple((v, index) for v in rows[index])
    return (index, index, ids, ids, index)


def combine(a, b, color):
    assert a[1]+1 == b[0]
    return (a[0], b[1], tuple(map(min, a[2], b[2])), tuple(map(max, a[3], b[3])),
            (color, a[4], b[4]))


def required(node, color, previous=UNBOUND):
    lower, upper = map(list, previous)
    for i, sign in enumerate(color):
        if sign >= 0:
            val, arg = node[3][i]
            lower[i] = max(lower[i], (val + (sign > 0 and color != MONOTONE), arg))
        if sign <= 0:
            val, arg = node[2][i]
            upper[i] = min(upper[i], (val - (sign < 0), arg))
    return lower, upper


def outside(point, window):
    for i, ((lo, x), (hi, y)) in enumerate(zip(*window)):
        if point[i] < lo:
            return x
        if point[i] > hi:
            return y
    return None


def obstruction(rows, root, x, y, j):
    r = j-1
    d = relation(rows[r], rows[j])

    def old(i):
        return relation(rows[i], rows[r])

    def new(i):
        return relation(rows[i], rows[j])

    assert new(x) != old(x) and new(y) != d
    if new(x) != d:
        return x, r, j
    if new(y) != old(y):
        return y, r, j
    if x < y:
        return x, y, r, j
    first, last = root[:2]
    assert first <= y < x <= last
    for i in (first, last):
        if new(i) not in (old(i), d):
            return i, r, j
    if new(first) == d:
        return first, y, r, j
    if new(last) != d:
        return x, last, r, j
    assert relation(rows[first], rows[last]) != old(first)
    return first, last, r, j


def parse(rows, cap):
    """Output block, first excluded index and a short rejection certificate."""
    frames = []
    start = 0
    n = len(rows)
    for j in range(1, n+1):
        prior = leaf(rows, j-1)
        reason = None
        if j == n or j-start == cap:
            reason = () if j == n else (start, j)
        else:
            q = rows[j]
            d = relation(rows[j-1], q)
            while frames:
                block, color, constraints = frames[-1]
                x = outside(q, constraints)
                if x is None:
                    break
                y = outside(q, required(block, d))
                if y is not None:
                    reason = obstruction(rows, block, x, y, j)
                    break
                frames.pop()
                prior = combine(block, prior, color)
        if reason is None:
            assert prior[0] == prior[1] or relation(rows[prior[0]], rows[prior[1]]) != d
            live = frames[-1][2] if frames else UNBOUND
            window = required(prior, d, live)
            assert outside(q, window) is None
            frames.append((prior, d, window))
        else:
            while frames:
                node, color, _ = frames.pop()
                prior = combine(node, prior, color)
            yield prior, reason
            start = j


def emit(tree, order):
    if type(tree) is int:
        yield tree
    else:
        color, left, right = tree
        if next(color[r] for r in order if color[r]) < 0:
            left, right = right, left
        yield from emit(left, order)
        yield from emit(right, order)


def oracle(rows, cap, earliest=None):
    """Compute true optimal segmentation with all six sorted orders as input."""
    n = len(rows)
    begin = [set() for _ in range(n+1)]
    sorted_axes = [sorted(range(n), key=lambda i: key(rows[i]))
                   for key in (itemgetter(*order) for order in ORDERS)]
    opt = [0]
    for end in range(1, n+1):
        for start in range(end-1, max(-1, end-cap-1), -1):
            if start+1 == end:
                begin[end].add(start)
                continue
            views = [[i for i in order if start <= i < end] for order in sorted_axes]
            for split in tuple(begin[end]):
                if start not in begin[split]:
                    continue
                width = split-start
                if all(max(a[:width]) < split or max(a[-width:]) < split for a in views):
                    begin[end].add(start)
                    break
        if earliest is not None:
            earliest.append(min(begin[end]))
        opt.append(1+min(opt[i] for i in begin[end]))
    return opt[-1]


def verify(rows, cap, counts):
    blocks = list(parse(rows, cap))
    assert len(blocks) == oracle(rows, cap)
    cursor = 0
    for (first, last, _, _, tree), why in blocks:
        assert first == cursor and 1 <= last-first+1 <= cap
        for order in ORDERS:
            key = itemgetter(*order)
            want = sorted(range(first, last+1), key=lambda i: key(rows[i]))
            assert list(emit(tree, order)) == want
        if why:
            assert first <= why[0] and why[-1] == last+1
            if len(why) == 2:
                assert last+1-first == cap
            else:
                assert len(why) in (3,4) and list(why) == sorted(set(why))
                assert oracle([rows[i] for i in why], 5) > 1
        cursor = last+1
        counts[len(why)] += 1
    assert cursor == len(rows)
    counts["trials"] += 1
    counts["blocks"] += len(blocks)


def instances():
    for dims in ((2,2,3), (3,2,2), (2,3,2)):
        cube = tuple(product(*(range(d) for d in dims)))
        for m in range(1 << len(cube)):
            yield "ties", [v for i,v in enumerate(cube) if m & (1<<i)]
    for p in permutations(range(5)):
        for o in permutations(range(5)):
            yield "distinct", list(zip(range(5), p, o))
    for o in permutations(range(7)):
        yield "one_role", [(i,0,y) for i,y in enumerate(o)]
    for s in product((0,1), repeat=8):
        yield "extreme", [(i, ALL if s[i] else 0, 0 if s[i] else ALL) for i in range(8)]


def memory_bound():
    for n in range(1,6):
        states = set()
        for values in combinations(range(9), n):
            prefix = [3*i+1 for i in values] + [28]
            bits = []
            for j in range(9):
                stream = [(i,0,y) for i,y in enumerate(prefix+[3*j, 3*j+2])]
                valid = len(list(parse(stream, len(stream)))) == 1
                assert valid == (j not in values)
                bits.append(valid)
            states.add(tuple(bits))
        assert len(states) == comb(9,n)
        print("lower", n, len(states))


def main():
    totals = {}
    for name, rows in instances():
        counts = totals.setdefault(name, Counter())
        verify(rows, 16, counts)
        if name == "ties":
            verify(rows, 4, counts)
    for name, counts in totals.items():
        print(name, *(counts[k] for k in ("trials","blocks",2,3,4)))
    memory_bound()


if __name__ == "__main__":
    main()
