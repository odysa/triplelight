"""Two fixed physical RDF joins. Standard library, integer dictionary IDs."""

from collections import defaultdict
from struct import pack, unpack_from


class Domain:
    def __init__(self, n):
        assert n >= 1
        self.n = n
        self.M = 4 * n
        self.p, self.b, self.c = 4 * n, 4 * n + 1, 4 * n + 2
        self.first = 4 * n + 3
        self.marker = self.first + 2 * n
        self.v = self.marker + 1
        self.u = self.v + self.M
        self.t = self.u + n
        self.total = 2 * n * self.M + n

    def label(self, j, bit):
        return self.first + 2 * j + bit

    def triples(self, x):
        """Numerical (s,p,o). All IDs can be distinct IRIs in this order."""
        n = self.n
        assert len(x) == n and all(v in (0, 1) for v in x)
        for j, bit in enumerate(x):
            for i, y in ((j, bit), (j + n, 1 - bit)):
                yield 2 * i, self.p, self.label(j, y)
                yield 2 * i + 1, self.p, self.marker
            yield self.u + j, self.b, self.label(j, 1)
            for bit_value in (0, 1):
                yield self.t + 2 * j + bit_value, self.c, self.label(j, bit_value)
        for i in range(self.M):
            yield self.v + i, self.b, self.marker

    def marker_binding(self, pair, offset):
        assert 0 <= pair < 2 * self.n and 0 <= offset < self.M
        return 2 * pair + 1, self.marker, self.v + offset

    def known_pair(self, pair, prev, y):
        j = pair % self.n
        assert 0 <= pair < 2 * self.n and 0 <= prev <= self.n
        assert y in (0, 1) and prev + y <= self.n
        return 2 * pair, self.label(j, 1), self.u + j


class Index:
    """Lossless outer F and exact inverse for the verification harness."""

    def __init__(self, d, x):
        data = tuple(d.triples(x))
        assert len(set(data)) == len(data) == 11 * d.n
        self.d = d
        pso = sorted((p, s, o) for s, p, o in data)
        pos = sorted((p, o, s) for s, p, o in data)
        self.forward = [o for p, s, o in pso if p == d.p]
        assert [s for p, s, o in pso if p == d.p] == list(range(4 * d.n))
        self.postings = defaultdict(list)
        self.inner = defaultdict(list)
        for p, o, s in pos:
            if p == d.p:
                self.postings[o].append(s)
            else:
                self.inner[p, o].append(s)
        # Marker coordinates and every public margin must be independent of x.
        assert self.postings[d.marker] == list(range(1, 4 * d.n, 2))
        for g in range(d.first, d.marker):
            assert len(self.postings[g]) == 1
            i = self.postings[g][0]
            assert i // (4 * d.n) == 0 and self.forward[i] == g
            assert i // (2 * d.n) == int(x[(g - d.first) // 2] != (g - d.first) % 2)

    def expand(self, p):
        return tuple((i, g, s) for i, g in enumerate(self.forward) for s in self.inner[p, g])


class Read:
    """One signal returned per F or exact ranked-posting access."""

    def __init__(self, index, mode):
        self.index = index
        self.mode = mode
        self.count = 0

    def __call__(self, j):
        d = self.index.d
        assert 0 <= j < d.n
        self.count += 1
        if self.mode == "slot":
            return int(self.index.forward[2 * j] == d.label(j, 1))
        assert self.mode == "posting"
        return int(self.index.postings[d.label(j, 1)][0] < 2 * d.n)


class Packed:
    """Public block width h. Two LE u64 words per group of field counts."""

    @staticmethod
    def encode(x, h):
        w = h.bit_length()
        u = 64 // w
        assert u > 0
        out = bytearray()
        prefix = 0
        for start in range(0, len(x), h * u):
            word = 0
            init = prefix
            for k, j in enumerate(range(start, min(len(x), start + h * u), h)):
                c = sum(x[j : j + h])
                word |= c << (k * w)
                prefix += c
            out += pack("<QQ", init, word)
        return bytes(out)

    def __init__(self, n, h, raw):
        assert 1 <= h <= n
        self.n, self.h, self.raw = n, h, raw
        self.w = h.bit_length()
        self.u = 64 // self.w
        self.words = 0
        assert len(raw) == 16 * ((n + h * self.u - 1) // (h * self.u))

    def edges(self, j):
        block = j // self.h
        group, idx = divmod(block, self.u)
        prefix, word = unpack_from("<QQ", self.raw, 16 * group)
        self.words += 2
        mask = (1 << self.w) - 1
        for _ in range(idx):
            prefix += word & mask
            word >>= self.w
        return prefix, prefix + (word & mask)

    def pair(self, i, read):
        j = i % self.n
        left = j // self.h * self.h
        right = min(left + self.h, self.n)
        a, b = self.edges(j)
        if j - left + 1 <= right - j:
            value = a + sum(read(k) for k in range(left, j))
            x = read(j)
        else:
            x = read(j)
            value = b - x - sum(read(k) for k in range(j + 1, right))
        if i < self.n:
            return value, x
        total = self.edges(self.n - 1)[1]
        return total + j - value, 1 - x


def page_b(d, rank, length, advice, read):
    """No access to the input except the metered read and serialized advice."""
    assert 1 <= length <= d.n and 0 <= rank <= d.total - length
    pair, a = divmod(rank, d.M)
    if a + length > d.M:
        pair += 1
        a -= d.M
    if pair == 2 * d.n:
        prev, y = d.n, 0
    else:
        prev, y = advice.pair(pair, read)
    out = []
    for j in range(a, a + length):
        if j < prev:
            binding = d.marker_binding(pair - 1, d.M + j - prev)
        elif y and j == prev:
            binding = d.known_pair(pair, prev, y)
        else:
            binding = d.marker_binding(pair, j - prev - y)
        out.append(binding)
    return tuple(out)


def direct_advice(x, s):
    n = len(x)
    return tuple(x[j] for j in range(n) if (j + 1) * s // n > j * s // n)


def page_c(d, rank, length, stored, read):
    n, s = d.n, len(stored)
    assert 1 <= length <= n and 0 <= rank <= 2 * n - length
    out = []
    for i in range(rank, rank + length):
        j = i % n
        a = j * s // n
        x = stored[a] if (j + 1) * s // n > a else read(j)
        y = x if i < n else 1 - x
        out.append((2 * i, d.label(j, y), d.t + 2 * j + y))
    return tuple(out)
