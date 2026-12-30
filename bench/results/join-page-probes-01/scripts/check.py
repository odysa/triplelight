"""Exhaustive actual triple order, binding and advice checks on small cubes."""

import json
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
from itertools import product

from family import Domain, Index, Packed, Read, direct_advice, page_b, page_c


def mean_numerator(n, length, h):
    per = sum((min(n - i, h) + 1) ** 2 // 4 for i in range(0, n, h))
    return 8 * n * per - (length - 1)


def marker_strip(d, x, rows):
    n = d.n
    y = tuple(x) + tuple(1 - v for v in x)
    prev = 0
    for j, signal in enumerate(y):
        prev += signal
        a = j * d.M + n
        last = (j + 1) * d.M
        for ordinal in range(a, last):
            assert rows[ordinal] == (2 * j + 1, d.marker, d.v + ordinal - j * d.M - prev)
    assert prev == n
    return 2 * n * (d.M - n)


def check(n):
    d = Domain(n)
    counts = Counter()
    digest = sha256()
    for x in product((0, 1), repeat=n):
        index = Index(d, x)
        b, c = index.expand(d.b), index.expand(d.c)
        assert len(b) == d.total and len(c) == 2 * n
        counts["snapshots"] += 1
        counts["strip_rows"] += marker_strip(d, x, b)
        # Fixed positions of a compressed inverse reveal just those bits.
        # On the final first-half strip a flip of any not-yet-known bit
        # changes the output term at a public marker of fixed owner slot.
        central = (n - 1) * d.M + n
        for j in range(n):
            delta = 1 - 2 * x[j]
            changed = (*x[:j], 1 - x[j], *x[j + 1 :])
            second = Index(d, changed)
            other = second.expand(d.b)[central]
            assert other[:2] == b[central][:2] and other[2] == b[central][2] - delta
            for mode in ("slot", "posting"):
                read = Read(second, mode)
                assert [k for k in range(n) if read(k) != x[k]] == [j]
            counts["one_bit_flips"] += 1
        for h in range(1, n + 1):
            blob = Packed.encode(x, h)
            digest.update(blob)
            a = Packed(n, h, blob)
            for mode in ("slot", "posting"):
                for length in range(1, n + 1):
                    use = Read(index, mode)
                    total = 0
                    peak = 0
                    for r in range(d.total - length + 1):
                        use.count = a.words = 0
                        page = page_b(d, r, length, a, use)
                        truth = b[r : r + length]
                        assert page == truth, (x, h, mode, length, r, page, truth)
                        assert a.words in (0, 2, 4)
                        assert use.count <= (h + 1) // 2
                        total += use.count
                        peak = max(peak, use.count)
                        counts["B_pages_" + mode] += 1
                        counts["B_rows_" + mode] += length
                        counts["B_probes_" + mode] += use.count
                        counts["B_advice_words_" + mode] += a.words
                    assert total == mean_numerator(n, length, h)
                    assert peak == (h + 1) // 2
                    counts["cost_identities"] += 1
        for s in range(n + 1):
            stored = direct_advice(x, s)
            assert len(stored) == s
            for mode in ("slot", "posting"):
                for length in range(1, n + 1):
                    use = Read(index, mode)
                    peak = 0
                    for r in range(2 * n - length + 1):
                        use.count = 0
                        page = page_c(d, r, length, stored, use)
                        truth = c[r : r + length]
                        assert page == truth, (x, s, mode, length, r, page, truth)
                        peak = max(peak, use.count)
                        counts["C_pages_" + mode] += 1
                        counts["C_rows_" + mode] += length
                        counts["C_probes_" + mode] += use.count
                    assert peak == length - length * s // n
                    # Retain the original divisible-length counter so
                    # prior output stays comparable. The assertion above
                    # and the independent entropy check cover every L.
                    if n % length == 0:
                        counts["C_minimax_matches"] += 1
    return dict(counts, advice_sha256=digest.hexdigest())


def large():
    n = 4096
    d = Domain(n)
    x = tuple(1 if ((j * 104729 + 13) % 10007) % 7 < 3 else 0 for j in range(n))
    index = Index(d, x)
    assert len(index.postings[d.marker]) == 2 * n
    # Separate materialized cumulative degrees as a correctness reference.
    # The measured algorithm below never reads this structure.
    cuts = [0]
    for label in index.forward:
        cuts.append(cuts[-1] + len(index.inner[d.b, label]))
    assert cuts[-1] == d.total

    def reference(rank, length):
        start = bisect_right(cuts, rank) - 1
        end = bisect_right(cuts, rank + length - 1)
        out = []
        for i in range(start, end):
            g = index.forward[i]
            a = max(0, rank - cuts[i])
            b = rank + length - cuts[i]
            out.extend((i, g, k) for k in index.inner[d.b, g][a:b])
        return tuple(out)

    y = x + tuple(1 - v for v in x)
    prefix = [0]
    for bit in y:
        prefix.append(prefix[-1] + bit)
    out = []
    for h in (1, 8, 64, 256, 1024, 4096):
        payload = Packed.encode(x, h)
        p = Packed(n, h, payload)
        tests = 0
        peak = 0
        for length in (1, 127, n):
            for mode in ("slot", "posting"):
                # Cover block boundaries and both halves, without expanding
                # the complete 134,221,824-row join.
                for i in sorted(
                    {
                        0,
                        1,
                        h - 1,
                        (h - 1) // 2,
                        min(h, n - 1),
                        n - 1,
                        n,
                        n + 1,
                        n + h // 2,
                        n + h - 1,
                        2 * n - 2,
                        2 * n - 1,
                    }
                ):
                    events = {
                        0,
                        n - 1,
                        n,
                        d.M - length,
                        d.M - 1,
                        prefix[i],
                        max(0, prefix[i] - 1),
                    }
                    for a in sorted(events):
                        use = Read(index, mode)
                        page = page_b(d, i * d.M + a, length, p, use)
                        truth = reference(i * d.M + a, length)
                        assert page == truth and len(page) == length
                        assert use.count <= (h + 1) // 2
                        peak = max(peak, use.count)
                        tests += 1
        assert peak == (h + 1) // 2
        out.append(
            dict(
                h=h,
                bytes=len(payload),
                sha256=sha256(payload).hexdigest(),
                samples=tests,
                observed_peak=peak,
            )
        )
    return dict(n=n, source_triples=11 * n, join_rows=d.total, pages=out)


if __name__ == "__main__":
    assert __debug__
    data = {str(n): check(n) for n in range(1, 7)}
    print(json.dumps(dict(small=data, large=large()), indent=2, sort_keys=True))
