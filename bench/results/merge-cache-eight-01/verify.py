"""Finite upper bounds and matching concrete layouts. See PROOF.md."""
from itertools import combinations, pairwise
from math import comb

WIDTH = 8
SIZES = range(1, WIDTH + 1)


def projected_rows(m):
    """Filtered memo, oldest first. None covers nontargets and vacancies."""
    for s in range(m + 1):
        for present in combinations(range(m), s):
            for slots in combinations(range(WIDTH), s):
                row = [None] * WIDTH
                for slot, key in zip(slots, present, strict=True):
                    row[slot] = key
                yield row


def visits_until_quiet(m, row):
    """Collect the entire shared stream before routing to shards."""
    memo = row.copy()
    visits = []
    for active in range(WIDTH + 1):
        previous = len(visits)
        for key in range(m):
            if key in memo:
                p = memo.index(key)
                memo[p], memo[-1] = memo[-1], memo[p]
            else:
                visits.append(key)
                memo.pop(0)
                memo.append(key)
        if previous == len(visits):
            assert set(range(m)) <= set(memo)
            assert len(visits) <= m
            return visits, active
    raise AssertionError("no quiet pass")


def possible_misses(m, k, after, visits):
    """Greedily pack miss indices under initial-rank and spacing constraints."""
    earliest = [max(0, k - after[x]) if x in after else 0 for x in range(m)]
    counts = [0] * m
    for index, x in enumerate(visits):
        if index >= earliest[x]:
            counts[x] += 1
            earliest[x] = index + k + 1
    return counts


def row_bounds(m, row, visits, upper):
    """Update upper[k][d] for each admissible positive omission count."""
    after = {x: i for i, x in enumerate(reversed(row)) if x is not None}
    absent = m - len(after)
    if absent == 0:
        return
    first = min(after, default=m)
    prefix_end = max(
        (x for i, x in enumerate(row)
         if x is not None and row[i + 1:].count(None) > WIDTH - m),
        default=-1,
    )
    # For d < absent, ranks below first could have been displaced.
    # For d = absent, every absent key was omitted.
    partial = []
    full = []
    for x in range(m):
        missing = x not in after
        prefix = x <= prefix_end
        base = int(prefix or missing)
        partial.append(base + int(prefix and missing and x > first))
        full.append(base + int(prefix and missing))
    for k in SIZES:
        counts = possible_misses(m, k, after, visits)
        for d in range(max(1, absent - first), absent + 1):
            credits = full if d == absent else partial
            bound = sum(max(0, u - c) for u, c in zip(counts, credits, strict=True))
            upper[k][d] = max(upper[k][d], bound)


def repeated_upper():
    upper = [[0] * (WIDTH + 1) for _ in range(WIDTH + 1)]
    counts = []
    active_counts = [0] * 4
    for m in SIZES:
        n = 0
        for row in projected_rows(m):
            visits, active = visits_until_quiet(m, row)
            assert active <= 3
            active_counts[active] += 1
            row_bounds(m, row, visits, upper)
            n += 1
        assert n == comb(WIDTH + m, m)
        counts.append(n)
    print("Projected rows by target length", *counts, "total", sum(counts))
    print("Rows with 0, 1, 2 or 3 passes reaching shared", *active_counts)
    return upper


def first_upper(k, d):
    """Analytic bound for one complete pass from PROOF.md."""
    return int(1 <= d <= 6 and (k <= d or (d >= 2 and k <= 4)))


def shard_zero(count):
    return tuple(16 * i for i in range(1, count + 1))


def layouts(k, d):
    """Yield triples of full preparation, filtered preparation and target."""
    a = tuple(range(1, d + 1))
    yield a, (), a
    if d > 6 or k >= 7:
        return

    # Single-pass witnesses. The second family needs two off-shard omissions.
    head = tuple(range(1, 9 - d))
    tail = shard_zero(d + 1)
    yield head + tail, head + tail[-1:], (1,) + tail
    if d in (2, 3) and k <= 4:
        seq = shard_zero(d + 5)
        start = (1, 2, 3)
        yield start + seq, (1,) + seq[:6] + seq[-1:], start + seq[:6 - d] + seq[6:]

    # Further witnesses attain maxima across repeated passes.
    if d == 1:
        a = (1, 2, 3, 16, 20, 21, 22, 32, 48)
        yield a, a[:-1], (1, 2, 16, 32, 48)
        a = (1, 2) + shard_zero(7)
        yield a, a[:-1], (1, 16, 96, 112)
    if 2 <= d <= 5:
        head = tuple(range(1, d + 1)) + tuple(range(9, 16 - d))
        tail = shard_zero(d + 1)
        yield head + tail, head + (32,), (2, 9) + tail
        head = shard_zero(5 - d) + (81,)
        tail = shard_zero(d + 7)[5:]
        a = head + tuple(range(82, 82 + d)) + tail
        yield a, a[:8], head + tail
    if d in (3, 4) and k <= 3:
        a = (1, 2, 3, 16, 32, 36, 48, 64, 80, 96, 112, 128)[:8 + d]
        yield a, (1,) + a[3:9] + a[-1:], a[:4] + (36,) + a[9:]


def shared_trace(capacities, prepare, target, *later):
    """Use cold admissions until each shard's first hit, then require only hits."""
    if isinstance(capacities, int):
        capacities = (capacities,) * 16
    memo = []
    shards = [[] for _ in range(16)]
    hit_seen = set()
    misses = []
    for scan in (prepare, target, *later):
        here = []
        for key in scan:
            if key in memo:
                j = memo.index(key)
                memo[0], memo[j] = memo[j], memo[0]
                continue
            memo = [key] + memo[:WIDTH - 1]
            shard = key % 16
            queue = shards[shard]
            if key in queue:
                hit_seen.add(shard)
            else:
                assert shard not in hit_seen
                here.append(key)
                if len(queue) == capacities[shard]:
                    queue.pop(0)
                queue.append(key)
        misses.append(tuple(here))
    assert misses[0] == prepare
    if len(target) <= WIDTH:
        assert set(target) <= set(memo)
    return misses[1:]


def witness_values(k, d, a, f, b):
    assert all(tuple(sorted(set(row))) == row for row in (a, f, b))
    assert (set(f) | set(b)) <= set(a)
    # Only residue zero can hold multiple keys. A shift can move it to any shard.
    off_shard = [x % 16 for x in a if x % 16]
    assert len(off_shard) == len(set(off_shard))
    assert len(set(off_shard)) < 15  # Room for extra omitted nontargets.
    assert len(set(b) - set(f)) == len(a) - len(f) == d
    old1, old2 = shared_trace(k, a, b, b)
    new1, new2 = shared_trace(k, f, b, b)
    assert not old2
    one = len(new1) - len(old1) - d
    return one, one + len(new2)


def check_examples():
    a = (1, 2, 3, 16, 20, 21, 22, 32, 48)
    b = (1, 2, 16, 32, 48)
    assert shared_trace(1, a, b, b) == [(), ()]
    assert shared_trace(1, a[:-1], b, b) == [(48,), (16, 48)]

    a = (16, 17, 18, 19, 32, 35, 36, 48, 64)
    b = (16, 17, 18, 32, 48, 64)
    old = shared_trace(1, a, b, b, b)
    new = shared_trace(1, a[:-1], b, b, b)
    assert old == [(16,), (), ()] and new == [(64,), (32, 64), (16,)]
    net = [-1]  # One fewer preparation miss.
    for left, right in zip(old, new, strict=True):
        net.append(net[-1] + len(right) - len(left))
    print("Combined surplus after 1, 2 and 3 passes in delayed example", *net[1:])

    a = (1, 2, 3, 4, 5, 6, 7, 16, 32)
    b = (1, 2, 3, 4, 5, 6, 16, 32)
    tail = (16, 1, 6, 32, 2, 16, 3, 32, 4, 16, 5, 32, 16)
    assert shared_trace(1, a, b, tail) == [(), ()]
    assert shared_trace(1, a[:-1], b, tail) == [(32,), (16, 32, 16, 32, 16)]


def check_overflow():
    """Exercise both sides of the analytic fixed-capacity threshold."""
    slots = (1, 2) + (3,) * 14
    total = sum(slots)
    full = tuple(sorted(i + 16 * j for i, n in enumerate(slots) for j in range(n)))
    for a in (full[:-1], full, full + (48,), full + (48, 64)):
        old = shared_trace(slots, a, a, a)
        new = shared_trace(slots, (), a, a)
        expected = len(a) if len(a) <= total else total - min(slots)
        assert len(new[0]) - len(old[0]) == expected
        assert old[1] == new[1]


def main():
    upper = repeated_upper()
    count = 0
    print("Columns give omitted targets 1 through 8 in each group")
    print("k  one pass         two or more passes")
    for k in SIZES:
        first, repeated = [], []
        for d in SIZES:
            pairs = [witness_values(k, d, *layout) for layout in layouts(k, d)]
            count += len(pairs)
            one, many = map(max, zip(*pairs, strict=True))
            assert one == first_upper(k, d), (k, d, one)
            assert many == upper[k][d], (k, d, many, upper[k][d])
            first.append(one)
            repeated.append(many)
        for row in (first, repeated):
            assert all(x <= y + 1 for x, y in pairwise(row))
        print(k, "", *first, "", *repeated)
    print("Matching upper and lower bounds for both groups")
    print("Concrete layouts including capacity", count)
    check_examples()
    check_overflow()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    main()
