"""Certified finite lower bounds. All optimization comparisons are integer exact."""

import json
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from compact import shape


def ceil(a, b):
    return -(-a // b)


@lru_cache(None)
def costs(n):
    # a[d] = floor(8 log_2(2**d / binom(d, floor(d/2)))).
    a = [0]
    c = 1
    for d in range(1, n + 1):
        if d & 1:
            c = c * d // ((d + 1) // 2)
        else:
            c *= 2
        a.append(8 * d - (c**8 - 1).bit_length())
        # Independent floor check without floating logarithms.
        assert (1 << (8 * d - a[-1])) >= c**8
        if 8 * d > a[-1]:
            assert (1 << (8 * d - a[-1] - 1)) < c**8
    return a


def lower(n, length, s, b=1):
    cost = costs(n)
    strip = 4 * n - length - n + 1
    starts = 8 * n * n + n - length + 1
    worst, warg = 0, 0
    mean_num, mean_den, marg = 0, 1, 0
    for d in range(1, n + 1):
        a = cost[d]
        k = n // d
        t = ceil(d * (a * k - 8 * s), b * a * k)
        if t > worst:
            worst, warg = t, d
        # The two halves have separate batches. Clip their bounds at zero.
        rest = (n - d) * a - 8 * d * s
        p = strip * d * (max(0, rest + a) + max(0, rest))
        q = b * starts * a
        if p * mean_den > q * mean_num:
            mean_num, mean_den, marg = p, q, d
    return dict(
        bits=s,
        worst=worst,
        worst_block=warg,
        mean_floor_1e6=mean_num * 1000000 // mean_den,
        mean_block=marg,
        mean_exact=str(Fraction(mean_num, mean_den)),
    )


def checkpoint(n, length, h, b=1):
    k = ceil(n, h)
    w = h.bit_length()
    ideal = k * w
    physical = 128 * ceil(k, 64 // w)
    compact = 8 * shape(n, h)[-1]
    per = sum(ceil(min(i + 1, q - i), b) for q in [min(n, h)] for i in range(q)) * (n // h)
    q = n % h
    per += sum(ceil(min(i + 1, q - i), b) for i in range(q))
    work = 8 * n * per - (length - 1)
    starts = 8 * n * n + n - length + 1
    ans = dict(
        n=n,
        length=length,
        h=h,
        b=b,
        worst=ceil(h, 2 * b),
        mean_ceil_1e6=ceil(work * 1000000, starts),
        mean_exact=str(Fraction(work, starts)),
        ideal=lower(n, length, ideal, b),
        packed=lower(n, length, physical, b),
        compact=lower(n, length, compact, b),
    )
    if b == 1:
        unrefined = max(0, n - compact)
        ans.update(
            direct_worst_at_equal_bits=unrefined,
            direct_strip_mean_at_equal_bits=str(Fraction(unrefined, 2)),
        )
    for name in ("ideal", "packed", "compact"):
        assert ans[name]["worst"] <= ans["worst"]
        assert Fraction(ans[name]["mean_exact"]) <= Fraction(ans["mean_exact"])
    return ans


def single(n, s):
    # Union bound over 2^s candidate trees. Equality when at least two
    # bits are always hidden cannot cover the all-zero snapshot.
    uncert = 0
    central = 1
    for j in range(1, n + 1):
        central = central * j // ((j + 1) // 2) if j & 1 else central * 2
        if (central << s) > (1 << j) or j == 1 and (central << s) == 2:
            uncert = j
    return dict(s=s, lower=n - uncert, upper=max(0, n - (2**s - 1)))


def main():
    cases = [checkpoint(16, 4, h) for h in (2, 4, 8, 16)]
    cases += [checkpoint(64, 4, h) for h in (4, 8, 16, 32)]
    cases += [
        checkpoint(4096, 127, h) for h in (8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)
    ]
    grouped = [checkpoint(4096, 127, 64, b) for b in (1, 2, 4, 8, 16, 32, 64)]
    one = [single(4096, s) for s in (0, 1, 2, 3, 4, 5, 6, 7, 10, 12, 13)]
    oracle = json.loads(
        (Path(__file__).resolve().parent.parent / "expected" / "oracle.json").read_text()
    )
    checks = 0
    for title, rows in oracle.items():
        n = int(title)
        for label in ("markers", "B_one", "B_n"):
            for t, record in enumerate(rows[label]["by_read_cap"]):
                assert t >= lower(n, 1, record["bits"])["worst"]
                checks += 1
        for t, record in enumerate(rows["one_sum"]["by_read_cap"]):
            assert t >= single(n, record["bits"])["lower"]
            checks += 1
    print(
        json.dumps(
            dict(checkpoints=cases, grouped=grouped, one_query=one, oracle_checks=checks),
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    assert __debug__
    main()
