"""Positive-degree, single-predicate realization of the rank lower bound."""

import json
from collections import Counter, defaultdict
from itertools import product

from compact import Compact
from family import Read


class Self:
    def __init__(self, n):
        self.n = n
        self.M = 4 * n
        self.first = 7 * n + 1
        self.marker = self.first + 2 * n
        self.tail = 2 * n * (self.M + 1) + n
        self.total = self.M**2 + 5 * n

    def label(self, j, bit):
        return self.first + 2 * j + bit

    def marker_subject(self, j):
        assert 0 <= j < self.M
        if j < 2 * self.n:
            return 2 * j + 1
        a, b = divmod(j - 2 * self.n, 2)
        return 4 * self.n + 3 * a + 1 + b


class SelfIndex:
    def __init__(self, d, x):
        self.d = d
        p = 7 * d.n
        triples = []
        for i, bit in enumerate(x):
            for j, y in ((i, bit), (i + d.n, 1 - bit)):
                triples.append((2 * j, p, d.label(i, y)))
                triples.append((2 * j + 1, p, d.marker))
            tail = 4 * d.n + 3 * i
            triples.extend(
                [(tail, p, d.label(i, 1)), (tail + 1, p, d.marker), (tail + 2, p, d.marker)]
            )
        assert len(set(triples)) == len(triples) == 7 * d.n
        self.forward = [o for _, _, o in sorted(triples)]
        self.postings = defaultdict(list)
        for g, s in sorted((o, s) for s, _, o in triples):
            self.postings[g].append(s)
        assert self.postings[d.marker] == [d.marker_subject(j) for j in range(d.M)]
        for j in range(d.n):
            assert len(self.postings[d.label(j, 0)]) == 1
            assert len(self.postings[d.label(j, 1)]) == 2
            assert self.postings[d.label(j, 1)][1] == 4 * d.n + 3 * j
            # The enclosing block has 8n slots. Both first occurrences
            # lie in its first half. Quarter resolution separates them.
            for bit in (0, 1):
                pos = self.postings[d.label(j, bit)][0]
                assert pos // (4 * d.n) == 0
                assert pos // (2 * d.n) == int(bit != x[j])
        assert all(i // (8 * d.n) == 0 for col in self.postings.values() for i in col)

    def expand(self):
        return tuple((s, g, u) for s, g in enumerate(self.forward) for u in self.postings[g])


def page(d, r, length, advice, read):
    n, M = d.n, d.M
    assert 1 <= length <= n and 0 <= r <= d.total - length
    result = []
    if r + length <= d.tail:
        i, a = divmod(r, M + 1)
        if a + length > M + 1:
            i += 1
            a -= M + 1
        if i == 2 * n:
            prev, y = n, 0
        else:
            prev, y = advice.pair(i, read)
        for k in range(a, a + length):
            if k < prev:
                result.append((2 * i - 1, d.marker, d.marker_subject(M + k - prev)))
            elif k < prev + 1 + y:
                # The first private inner subject is the outer one. A
                # matching g_i has the extra, public occurrence in the tail.
                inner = 2 * i if k == prev else 4 * n + 3 * (i % n)
                result.append((2 * i, d.label(i % n, y), inner))
            else:
                result.append((2 * i + 1, d.marker, d.marker_subject(k - prev - 1 - y)))
    else:
        for k in range(r, r + length):
            if k < d.tail:
                result.append((4 * n - 1, d.marker, d.marker_subject(M + k - d.tail)))
                continue
            j, a = divmod(k - d.tail, 2 * M + 2)
            pos = 4 * n + 3 * j
            if a < 2:
                inner = 2 * (j + n * (1 - read(j))) if a == 0 else pos
                result.append((pos, d.label(j, 1), inner))
            else:
                which, off = divmod(a - 2, M)
                result.append((pos + 1 + which, d.marker, d.marker_subject(off)))
    return tuple(result)


def test(n):
    d = Self(n)
    stats = Counter()
    for x in product((0, 1), repeat=n):
        index = SelfIndex(d, x)
        truth = index.expand()
        stats["snapshots"] += 1
        assert len(truth) == d.total
        prefix = 0
        for i, signal in enumerate(x + tuple(1 - v for v in x)):
            prefix += signal
            for a in range(n, d.M):
                row = truth[i * (d.M + 1) + 1 + a]
                assert row == (2 * i + 1, d.marker, d.marker_subject(a - prefix))
                stats["marker_checks"] += 1
        for h in range(1, n + 1):
            advice = Compact(n, h, Compact.encode(x, h))
            for mode in ("slot", "posting"):
                read = Read(index, mode)
                for length in range(1, n + 1):
                    high = 0
                    for r in range(d.total - length + 1):
                        read.count = advice.words = 0
                        got = page(d, r, length, advice, read)
                        assert got == truth[r : r + length], (
                            x,
                            h,
                            length,
                            r,
                            got,
                            truth[r : r + length],
                        )
                        assert read.count <= (h + 1) // 2 and advice.words <= 2
                        stats["pages_" + mode] += 1
                        stats["rows_" + mode] += length
                        stats["reads_" + mode] += read.count
                        high = max(high, read.count)
                    assert high == (h + 1) // 2
    return stats


if __name__ == "__main__":
    assert __debug__
    print(json.dumps({str(n): test(n) for n in range(1, 6)}, indent=2, sort_keys=True))
