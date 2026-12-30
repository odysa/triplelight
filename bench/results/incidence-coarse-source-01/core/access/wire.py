"""Checked byte windows into an already audited, immutable coarse image."""

from collections import Counter
from os import fstat, pread
from struct import unpack

MAX = (1 << 64) - 1


def check(ok, why):
    if not ok:
        raise ValueError(why)


def packed(bits):
    return 8 * ((bits + 63) // 64)


def width(d, t):
    m, big = sorted((d, t))
    if m == 0:
        return 0, 0, 0
    lo = (big // m).bit_length() - 1
    return m, lo, m + (big >> lo)


def length(d, t):
    m, lo, hi = width(d, t)
    return m * lo + hi


def field(raw, bit, n):
    check(0 <= bit <= bit + n <= 8 * len(raw), "bit extent")
    if not n:
        return 0
    return (int.from_bytes(raw[bit // 8 : (bit + n + 7) // 8], "little") >> (bit % 8)) & ((1 << n) - 1)


class Image:
    """One descriptor, no implicit buffering, a bounded ledger for this operation."""

    def __init__(self, fd, limit=32 << 20):
        self.fd = fd
        self.size = fstat(fd).st_size
        self.pages = set()
        self.byte_count = Counter()
        self.calls = self.total = 0
        check(0 < limit <= 32 << 20, "byte ceiling")
        self.limit = limit
        check(32 <= self.size <= 10_000_000_000, "file length")

    def read(self, kind, at, n):
        check(0 <= at <= at + n <= self.size and n <= 8 << 20, "read extent")
        if not n:
            return b""
        check(self.calls < 65536 and self.total + n <= self.limit, "probe budget")
        raw = pread(self.fd, n, at)
        self.calls += 1
        self.byte_count[kind] += len(raw)
        self.total += len(raw)
        if raw:
            self.pages.update(range(at // 4096, (at + len(raw) - 1) // 4096 + 1))
        check(len(raw) == n, "short read")
        return raw

    def report(self):
        out = dict(pread_calls=self.calls, bytes=self.total, by_region=dict(self.byte_count))
        for scale in (1, 4):
            pages = {p // scale for p in self.pages}
            unit = 4096 * scale
            out[str(unit)] = dict(
                distinct=len(pages),
                padded_bytes=len(pages) * unit,
                file_bytes=sum(min(unit, self.size - p * unit) for p in pages),
            )
        return out

    def extent(self, p):
        check(0 <= p <= MAX, "predicate ID")

        def record(at):
            return unpack("<4Q", self.read("directory", at, 32))

        magic, count, rows, start = record(self.size - 32)
        check(
            magic == int.from_bytes(b"TLCRS001", "little")
            and 1 <= count <= 100000
            and count <= rows <= 1300000000
            and start + 32 * (count + 1) == self.size,
            "footer",
        )
        low, high = 0, count
        while low < high:
            mid = (low + high) // 2
            key, n, at, size = record(start + mid * 32)
            if key == p:
                check(
                    1 <= n <= min(rows, 300000000)
                    and not (at | size) & 7
                    and at + size <= start
                    and 264 <= size <= 3 << 30,
                    "predicate extent",
                )
                return n, at, at + size
            if key < p:
                low = mid + 1
            else:
                high = mid
        raise ValueError("predicate absent")


class Lane:
    """Byte-aligned packed array. Reads charge even a second visit to the same byte."""

    def __init__(self, image, kind, at, bits):
        self.image, self.kind, self.at, self.bits = image, kind, at, bits
        self.end = at + packed(bits)

    def slice(self, bit, n):
        check(0 <= bit <= bit + n <= self.bits, "lane extent")
        size = ((bit & 7) + n + 7) // 8 if n else 0
        return self.image.read(self.kind, self.at + bit // 8, size)

    def item(self, i, w):
        bit = i * w
        return field(self.slice(bit, w), bit & 7, w)


class Axis:
    def __init__(self, image, at, end, n):
        check(at + 24 <= end, "axis extent")
        count, base, code = unpack("<3Q", image.read("headers", at, 24))
        check(count == n and (code <= 65 or 134 <= code <= 138), "axis shape")
        self.n, self.base, self.code = n, base, code
        self.directory = at + 24
        payload = self.directory
        if code <= 64:
            bits = n * code
        elif code == 65:
            check(n >= 2 and base + n - 1 <= MAX, "unit axis")
            bits = 0
        else:
            self.span = 1 << (code - 128)
            payload += 16 * ((n + self.span - 1) // self.span)
            bits = 64 * base
        self.data = Lane(image, "axes", payload, bits)
        self.end = self.data.end
        check(self.end <= end, "axis overrun")

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        return next(self.values(i, i + 1))

    def values(self, i, stop):
        """One span per touched packed page, rather than one pread per end."""
        check(0 <= i < stop <= self.n and stop - i <= 4097, "axis range")
        while i < stop:
            if self.code < 66:
                base = self.base
                w, step = (0, 1) if self.code == 65 else (self.code, 0)
                j, at, take = i, 0, stop - i
            else:
                page, j = divmod(i, self.span)
                base, meta = unpack("<QQ", self.data.image.read("axes", self.directory + 16 * page, 16))
                w, step, at = meta & 127, (meta >> 7) & 1, (meta >> 8) * 64
                take = min(stop - i, self.span - j)
                check(
                    w <= 64 and at + min(self.span, self.n - page * self.span) * w <= self.data.bits,
                    "axis page",
                )
            raw = self.data.slice(at + j * w, take * w)
            skip = (j * w) & 7
            for k in range(take):
                value = base + step * (j + k) + field(raw, skip + k * w, w)
                check(value <= MAX, "axis overflow")
                yield value
            i += take


class Frame:
    def __init__(self, image, p):
        self.p = p
        n, at, end = image.extent(p)
        header = image.read("headers", at, 120)
        magic, parts, count, key, size, g, tag = unpack("<8s5Q8s", header[:56])
        check(
            (magic, parts, count, key, size, tag) == (b"TLRECT02", 1, n, p, n, b"COARSE01")
            and 1 <= g <= n,
            "frame identity",
        )
        mark, mode, b, r, *hot, hist = unpack("<8s7Q", header[56:])
        check(
            mark == b"TLBLK001"
            and mode in b"FHI"
            and 9 <= b <= 19
            and 64 <= r <= 4096
            and not r & (r - 1)
            and (mode == ord("I") or r == 64),
            "descriptor",
        )
        self.n, self.g, self.mode, self.b, self.r = n, g, chr(mode), b, r
        self.block = 1 << b
        self.q = q = (n + self.block - 1) // self.block
        check(q <= 1024 and (q > 1 or b == 9) and hist <= length(n, g * (q - 1)), "histogram bound")
        t = min(3, g)
        check(
            hot[:t] == sorted(set(hot[:t])) and hot[t - 1] < g and hot[t:] == [MAX] * (3 - t),
            "hot ordinals",
        )
        self.hot = hot
        self.s = Axis(image, at + 120, end, n)
        self.e = Axis(image, self.s.end, end, g)
        self.o = Axis(image, self.e.end, end, g)
        check(self.o.end + 72 <= end, "singleton extent")
        unit = 65 if g > 1 else 0
        check(
            unpack("<9Q", image.read("headers", self.o.end, 72)) == (g, 0, unit, g, 1, unit, 0, 0, 0),
            "singleton",
        )
        groups = (g - 1) // r
        sample = tail = 0
        if self.mode == "F":
            self.w = (g - 1).bit_length()
        elif self.mode == "H":
            check(g >= 4, "short hot alphabet")
            self.w = 2
            self.cold = n - sum(self.degree(x) for x in hot)
            check(g - 3 <= self.cold <= n - 3, "cold mass")
            self.tw = (g - 4).bit_length()
            sample, tail = 32 * (q - 1), self.cold * self.tw
        else:
            self.w = b
            sample = (b + 1) * groups * q
        self.hist = Lane(image, "histogram", self.o.end + 72, hist)
        self.walk = Lane(image, "walk", self.hist.end, 64 * groups)
        self.samples = Lane(image, "samples", self.walk.end, sample)
        self.main = Lane(image, "main", self.samples.end, n * self.w)
        self.tail = Lane(image, "tail", self.main.end, tail)
        check(self.tail.end == end, "navigation extent")

    def start(self, x):
        check(0 <= x <= self.g, "object boundary")
        return self.e[x - 1] if x else 0

    def degree(self, x):
        a, b = self.start(x), self.start(x + 1)
        check(a < b <= self.n, "posting extent")
        return b - a

    def span(self, j):
        check(0 <= j < self.q, "block")
        return min(self.block, self.n - j * self.block)
