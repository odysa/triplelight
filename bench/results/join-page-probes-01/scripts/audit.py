"""Independent finite checks using only the standard library and no source imports."""

from collections import Counter, defaultdict
from functools import lru_cache
from itertools import accumulate, product
from json import dumps

stats = Counter()


def known(n, L):
    """Optimize over every small arbitrary advice class and every adaptive bit tree."""
    states = tuple(product((0, 1), repeat=n))
    allmask = (1 << len(states)) - 1
    columns = tuple(sum(x[i] << j for j, x in enumerate(states)) for i in range(n))
    queries = [tuple(j % n for j in range(start, start + L)) for start in range(2 * n - L + 1)]
    weights = [(i + 1) ** 2 for i in range(len(queries))]
    outcomes = [tuple(tuple(x[i] for i in q) for x in states) for q in queries]

    @lru_cache(None)
    def local(mask, j, mean):
        if len({outcomes[j][i] for i in range(len(states)) if mask >> i & 1}) == 1:
            return 0
        children = [
            (local(mask & c, j, mean), local(mask & ~c, j, mean))
            for c in columns
            if mask & c and mask & ~c
        ]
        if mean:
            return mask.bit_count() + min(a + b for a, b in children)
        return 1 + min(max(a, b) for a, b in children)

    @lru_cache(None)
    def partition(mask, k, mean):
        if k >= mask.bit_count():
            return 0
        if k == 1:
            if mean:
                return sum(local(mask, j, True) * w for j, w in enumerate(weights))
            return max(local(mask, j, False) for j in range(len(queries)))
        answer = partition(mask, 1, mean)
        rest = mask & (mask - 1)
        u = rest
        while u:
            x = partition(mask ^ u, 1, mean)
            y = partition(u, k - 1, mean)
            answer = min(answer, x + y if mean else max(x, y))
            u = (u - 1) & rest
        return answer

    cover = sorted(
        sum(w for q, w in zip(queries, weights, strict=True) if i in q) for i in range(n)
    )
    for s in range(n + 1):
        assert partition(allmask, 1 << s, False) == L - (L * s) // n
        assert partition(allmask, 1 << s, True) == sum(cover[: n - s]) * (1 << n)
        stats["arbitrary_advice_optimizations"] += 2
    partition.cache_clear()
    local.cache_clear()


def schedule(n, L):
    for s in range(n + 1):
        data = [(i + 1) * s // n - i * s // n for i in range(n)]
        a = list(accumulate(data * 2, initial=0))
        hits = [a[j + L] - a[j] for j in range(2 * n - L + 1)]
        assert min(hits) == L * s // n
        assert sum(hits[:n]) == L * s
        stats["schedules"] += 1


def join(outer, inner):
    postings = defaultdict(list)
    for i, x in enumerate(inner):
        postings[x].append(i)
    return tuple((i, x, j) for i, x in enumerate(outer) for j in postings[x])


def families(x):
    n = len(x)
    M = 4 * n
    z = 2 * n
    y = x + tuple(1 - b for b in x)
    labels = [2 * (j % n) + b for j, b in enumerate(y)]
    outer = [c for g in labels for c in (g, z)]
    private = [2 * j + 1 for j in range(n)]
    long = outer + [c for g in private for c in (g, z, z)]
    outputs = (join(outer, [z] * M + private), join(long, long))
    known = join(outer, range(2 * n))
    assert known == tuple((2 * i, g, g) for i, g in enumerate(labels))
    assert list(map(len, outputs)) == [8 * n * n + n, 16 * n * n + 5 * n]
    for i, g in enumerate(private):
        where = long.index(g)
        assert where // (2 * n) == 1 - x[i] and where // (4 * n) == 0
        stats["self_digit_checks"] += 1
    marker_order = [j for j, c in enumerate(long) if c == z]
    pref = list(accumulate(y, initial=0))
    for selfmode, truth in enumerate(outputs):
        stride = M + selfmode
        tail = 2 * n * stride + n
        marker = marker_order if selfmode else list(range(M))

        def record(pair, j, marker=marker):
            assert 0 <= pair < 2 * n and 0 <= j < M
            return (2 * pair + 1, z, marker[j])

        for i in range(2 * n):
            for d in range(n, M):
                rank = stride * i + selfmode + d
                assert truth[rank] == record(i, d - pref[i + 1])
                stats["revealing_starts"] += 1
        for L in range(1, n + 1):
            for start in range(len(truth) - L + 1):
                # All primary pairs use a common nominal boundary calculation.
                pair, off = divmod(start, stride)
                if off + L > stride:
                    pair += 1
                    off -= stride
                for step in range(L):
                    rank = start + step
                    if rank >= tail:
                        t, d = divmod(rank - tail, 2 * M + 2)
                        i = 4 * n + 3 * t
                        if d < 2:
                            got = (i, 2 * t + 1, i if d else 2 * t + 2 * n * (1 - x[t]))
                        else:
                            h, p = divmod(d - 2, M)
                            got = (i + 1 + h, z, marker[p])
                    elif start + L > tail:
                        got = record(2 * n - 1, M + rank - tail)
                    else:
                        j = off + step - pref[pair]
                        cnt = y[pair] + selfmode if pair < 2 * n else 0
                        if j < 0:
                            got = record(pair - 1, M + j)
                        elif j >= cnt:
                            got = record(pair, j - cnt)
                        elif selfmode:
                            got = (
                                2 * pair,
                                labels[pair],
                                2 * pair if j == 0 else 4 * n + 3 * (pair % n),
                            )
                        else:
                            got = (2 * pair, labels[pair], M + pair % n)
                    assert got == truth[rank]
                stats["self_pages" if selfmode else "B_pages"] += 1
    for d in range((n + 1) // 2, n + 1):
        # d is the bit budget bt. At most one contiguous interval is scanned.
        u = n - d
        front, back = sum(x[:u]), sum(x[d:])
        for i in range(n):
            f = x[: i + 1] if i < u else x[u : i + 1]
            h = x[i:] if i >= d else x[i:d]
            assert max(len(f), len(h)) <= d
            assert (sum(f[:-1]) + (front if i >= u else 0), f[-1]) == (pref[i], y[i])
            assert (i + sum(h) + (back if i < d else 0), 1 - h[0]) == (pref[n + i], y[n + i])
            stats["near_end_pairs"] += 2


if __name__ == "__main__":
    assert __debug__
    for n in range(1, 4):
        for width in range(1, n + 1):
            known(n, width)
    for n in range(1, 25):
        for width in range(1, n + 1):
            schedule(n, width)
    for n in range(1, 6):
        for x in product((0, 1), repeat=n):
            families(x)
    print(dumps(stats, sort_keys=True, indent=2))
