"""Necessary condition for m advice trees of depth t to cover Hamming weight."""

from math import comb


def crossing(n, t):
    """The numerator of TV(Hypergeom(n,w,t), Hypergeom(n,w+1,t))."""
    if not t:
        yield from (0 for _ in range(n))
        return
    g = comb(n - 1, t - 1)
    for w in range(n):
        yield g
        if w + 1 == n:
            break
        a = (w + 1) * t // (n + 1)
        step = (w + 2) * t // (n + 1) - a
        b = n - w - 1
        r = t - 1 - a
        if step:
            num, den = (w + 1) * r, (1 + a) * b
        else:
            num, den = (w + 1) * (b - r), (w + 1 - a) * b
        g, rem = divmod(g * num, den)
        assert not rem


def obstruction(n, t, m):
    c = comb(n, t)
    best = (0, 0, 0)
    start = value = 0
    for w, g in enumerate(crossing(n, t)):
        value += c - m * g
        if value > best[0]:
            best = value, start, w + 1
        if value < 0:
            start, value = w + 1, 0
    gap, a, b = best
    return (a, b) if gap > (m - 1) * c else None


def cutoff(n, m):
    lo, hi = -1, n
    while hi > lo + 1:
        mid = (lo + hi) // 2
        if obstruction(n, mid, m) is None:
            hi = mid
        else:
            lo = mid
    bad = obstruction(n, lo, m) if lo >= 0 else None
    return hi, bad


def check_small():
    checked = 0
    for n in range(1, 13):
        for t in range(n + 1):
            c = comb(n, t)
            delta = list(crossing(n, t))
            # Count urn outcomes directly. The common denominator is comb(n,t).
            col = [
                [comb(w, a) * comb(n - w, t - a) for a in range(t + 1)] for w in range(n + 1)
            ]
            for w, g in enumerate(delta):
                assert 2 * g == sum(abs(x - y) for x, y in zip(col[w], col[w + 1], strict=True))
            for a in range(n + 1):
                for b in range(a, n + 1):
                    assert sum(map(max, zip(*col[a : b + 1], strict=True))) == c + sum(
                        delta[a:b]
                    )
                    checked += 1
            for m in range(1, n + 2):
                impossible = any(
                    m * sum(map(max, zip(*col[a : b + 1], strict=True))) < (b - a + 1) * c
                    for a in range(n + 1)
                    for b in range(a, n + 1)
                )
                assert impossible == (obstruction(n, t, m) is not None)
    return checked


def central(n, m):
    lo, hi = -1, n
    while hi > lo + 1:
        mid = (lo + hi) // 2
        u = n - mid
        excess = m * comb(u, u // 2) - (1 << u)
        if excess > 0 or (excess == 0 and u <= 1):
            hi = mid
        else:
            lo = mid
    return hi


def panel(n):
    out = []
    for s in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13):
        m = 1 << s
        t, bad = cutoff(n, m)
        if bad:
            a, b = bad
            c = comb(n, t - 1)
            d = c + sum(g for w, g in enumerate(crossing(n, t - 1)) if a <= w < b)
            assert m * d < (b - a + 1) * c
        out.append(
            dict(
                s=s,
                layer_lower=t,
                central_lower=central(n, m),
                violated_at_previous_cap=bad,
                upper=max(0, n - (m - 1)),
            )
        )
    return out


if __name__ == "__main__":
    from json import dumps

    print(dumps(dict(checked=check_small(), n=4096, single_sum=panel(4096)), indent=2))
