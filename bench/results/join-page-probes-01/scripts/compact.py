"""Byte-rounded small blocks or one 64-bit group containing its base prefix."""

import json
from hashlib import sha256
from itertools import accumulate, product
from random import Random
from struct import pack, unpack_from

from family import Domain, Index, Packed, Read, page_b


def shape(n, h):
    assert 1 <= h <= n < 1 << 32
    w = h.bit_length()
    k = (n + h - 1) // h
    if k * w <= 64:
        return w, 0, k, (k * w + 7) // 8
    p = n.bit_length()
    u = (64 - p) // w
    assert u >= 1
    return w, p, u, 8 * ((k + u - 1) // u)


class Compact(Packed):
    @staticmethod
    def encode(x, h):
        w, p, u, size = shape(len(x), h)
        prefix = 0
        raw = bytearray()
        for start in range(0, len(x), u * h):
            word = prefix if p else 0
            for j, i in enumerate(range(start, min(len(x), start + u * h), h)):
                c = sum(x[i : i + h])
                word |= c << (p + j * w)
                prefix += c
            raw += pack("<Q", word) if p else word.to_bytes(size, "little")
        assert len(raw) == size
        return bytes(raw)

    def __init__(self, n, h, raw):
        self.n, self.h, self.raw = n, h, raw
        self.w, self.p, self.u, size = shape(n, h)
        self.words = 0
        assert len(raw) == size

    def edges(self, j):
        group, idx = divmod(j // self.h, self.u)
        self.words += 1
        if self.p:
            word = unpack_from("<Q", self.raw, 8 * group)[0]
            prefix = word & ((1 << self.p) - 1)
            word >>= self.p
        else:
            word = int.from_bytes(self.raw, "little")
            prefix = 0
        mask = (1 << self.w) - 1
        for _ in range(idx):
            prefix += word & mask
            word >>= self.w
        return prefix, prefix + (word & mask)


def test(x, hs):
    d = Domain(len(x))
    n = d.n
    # Endpoints are checked for every bit. Primary probe values on both
    # halves are checked independently on selected cells.
    index = Index(d, x)
    prefix = tuple(accumulate(x, initial=0))
    records = []
    for h in hs:
        blob = Compact.encode(x, h)
        s = Compact(n, h, blob)
        for j in range(n):
            assert s.edges(j) == (prefix[j // h * h], prefix[min(n, j // h * h + h)])
        high = 0
        calls = 0
        if n <= 64:
            tests = range(2 * n)
        else:
            tests = sorted({0, h // 2, h - 1, n - 1, n, n + h // 2, n + h - 1, 2 * n - 1})
        for i in tests:
            j = i % n
            for mode in ("slot", "posting"):
                rd = Read(index, mode)
                s.words = 0
                got = s.pair(i, rd)
                truth = (prefix[j], x[j]) if i < n else (prefix[-1] + j - prefix[j], 1 - x[j])
                assert got == truth
                assert 1 <= s.words <= 2
                assert rd.count <= (h + 1) // 2
                high = max(high, rd.count)
                calls += 1
        records.append(
            dict(
                n=n,
                h=h,
                bytes=len(blob),
                pairs=calls,
                peak=high,
                sha256=sha256(blob).hexdigest(),
            )
        )
    return records


if __name__ == "__main__":
    assert __debug__
    tiny = []
    for n in range(1, 7):
        for x in product((0, 1), repeat=n):
            tiny.extend(test(x, range(1, n + 1)))
    rng = Random(882)
    cases = []
    for n, hs in (
        (16, (1, 2, 4, 8, 16)),
        (64, (1, 4, 8, 16, 32)),
        (77, (3, 5, 9, 13, 19)),
        (4096, (8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)),
    ):
        cases.extend(test(tuple(rng.randrange(2) for _ in range(n)), hs))
    # Every page start at a 64-slot coarse block, both directions.
    d = Domain(16)
    x = tuple(rng.randrange(2) for _ in range(16))
    index = Index(d, x)
    truth = index.expand(d.b)
    counts = []
    for h in (4, 8, 16):
        s = Compact(d.n, h, Compact.encode(x, h))
        pages = probes = reads = high = 0
        for mode in ("slot", "posting"):
            for length in (1, 4, 16):
                for r in range(d.total - length + 1):
                    rd = Read(index, mode)
                    s.words = 0
                    assert page_b(d, r, length, s, rd) == truth[r : r + length]
                    assert s.words <= 2
                    pages += 1
                    probes += rd.count
                    reads += s.words
                    high = max(high, rd.count)
        counts.append(
            dict(
                h=h, bytes=len(s.raw), pages=pages, reads=probes, advice_fields=reads, peak=high
            )
        )
    print(
        json.dumps(
            dict(tiny_pairs=sum(v["pairs"] for v in tiny), cases=cases, root64=counts),
            indent=2,
            sort_keys=True,
        )
    )
