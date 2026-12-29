"""Exhaust a bounded domain against bisect and the row-by-row semijoin."""

import bisect
from itertools import combinations, combinations_with_replacement


def checked_lower(a, i, x):
    """Precondition a[i] < x <= a[-1]. Return lower bound, accepted."""
    p = i + (x - a[i])
    if p < len(a) and a[p - 1] < x <= a[p]:
        return p, True
    step = 1
    while i + step < len(a) and a[i + step] < x:
        step *= 2
    lo = i + step // 2 + 1
    hi = min(i + step, len(a) - 1)
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo, False


def check(a, keys, cuts):
    # The driver survives a match at the last row of a batch.
    emitted = []
    next_key = start = attempts = failures = skipped = defects = 0
    for stop in cuts:
        s = a[start:stop]
        bad = {j for j in range(1, len(s)) if s[j] != s[j - 1] + 1}
        charged = set()
        defects += len(bad)
        i = 0
        while i < len(s) and next_key < len(keys):
            x = keys[next_key]
            if x > s[-1]:
                break
            if s[i] < x:
                h, ok = checked_lower(s, i, x)
                assert h == bisect.bisect_left(s, x, i)
                attempts += 1
                skipped += h - i
                if not ok:
                    j = next(j for j in range(i + 1, h + 1) if j in bad)
                    assert j not in charged
                    charged.add(j)
                    failures += 1
                i = h
            if s[i] == x:
                emitted.append(start + i)
                i += 1
            else:
                assert s[i] > x
                next_key += 1
        start = stop
    assert start == len(a)
    assert emitted == [j for j, x in enumerate(a) if x in keys]
    assert failures <= min(defects, attempts, skipped)
    return attempts, failures, skipped, defects


def exercise():
    if not __debug__:
        raise ValueError("assertions must be enabled")
    counts = [0, 0, 0, 0]
    cases = 0
    ids = range(1, 6)
    drivers = [k for n in range(6) for k in combinations(ids, n)]
    for n in range(7):
        for a in combinations_with_replacement(ids, n):
            for k in drivers:
                for cuts in [(n,)] + [(j, n) for j in range(1, n)]:
                    counts = [v + t for v, t in zip(counts, check(a, k, cuts))]
                    cases += 1
    assert cases == 73952
    assert counts[0] > counts[1] > 0
    # Sharp bound, including an out-of-range last prediction.
    for d in range(1, 257):
        a = tuple(u for j in range(d) for u in (3*j + 1, 3*j + 3))
        k = a[1::2]
        assert check(a, k, [len(a)]) == (d, d, d, d)
    # A guessed row may match despite an earlier equal key. Holes and
    # repetitions can also cancel, yielding an exact prediction.
    assert checked_lower([1, 3, 3], 0, 3) == (1, False)
    assert checked_lower([1, 1, 3], 0, 3) == (2, True)
    assert checked_lower([0, 1, (1 << 64) - 1], 0, (1 << 64) - 1) == (2, False)
    print("checked", cases, "batch layouts and drivers", counts, "sharp through 256")


if __name__ == "__main__":
    exercise()
