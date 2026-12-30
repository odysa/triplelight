"""Address the audited TLSEG001 graph by its stored direct and inverse columns."""

from bisect import bisect_left, bisect_right
from struct import unpack

from schedule import COLUMNS, HERE, read, require


def pinned():
    read(HERE / "columns.py", COLUMNS)
    import columns

    return columns


columns = pinned()


class Fetch:
    """Adapt the old Packed decoder's struct reads to metered exact offsets."""

    def __init__(self, layout):
        self.layout = layout
        self.size = layout.size

    def unpack_from(self, image, at):
        return self.layout.unpack(image.read("axes", at, self.size))


# Private, single-process copy of the published columns module.
columns.PAGE = Fetch(columns.PAGE)
columns.WORD = Fetch(columns.WORD)


class Legacy(columns.Packed):
    def __len__(self):
        return self.n


class Tight(Legacy):
    """Read a field's covering bytes, matching coarse accounting instead of full words."""

    def __getitem__(self, i):
        require(0 <= i < self.n, "source ordinal")
        start, base, slope, width = self.block(i)
        if self.code > 65:
            i &= (1 << (self.code - 128)) - 1
        at, shift = divmod(i * width, 8)
        require(width <= 64 and start >= self.start, "packed field")
        count = (shift + width + 7) // 8
        require(
            start + at + count <= self.directory + self.size, "packed field overrun"
        )
        word = int.from_bytes(self.data.read("axes", start + at, count), "little")
        return base + slope * i + ((word >> shift) & ((1 << width) - 1))


def extent(image, p):
    magic, n, rows, base = unpack("<8s3Q", image.read("directory", image.size - 32, 32))
    require(
        magic == b"TLSEG001"
        and 1 <= n <= 100000
        and n <= rows <= 1300000000
        and image.size == base + 32 * (n + 1),
        "source footer",
    )
    low, high = 0, n
    while low < high:
        mid = (low + high) // 2
        key, count, start, size = unpack(
            "<4Q", image.read("directory", base + 32 * mid, 32)
        )
        if key == p:
            require(
                1 <= count <= 300000000
                and 248 <= size <= 3 << 30
                and start + size <= base
                and not (start | size) & 7,
                "source extent",
            )
            return count, start, start + size
        if key < p:
            low = mid + 1
        else:
            high = mid
    raise ValueError("source predicate absent")


def column(image, at, end, count, cls, optional=False):
    require(at + 24 <= end, "column extent")
    n, arg, code = unpack("<3Q", image.read("headers", at, 24))
    require(
        n == count or (optional and (n, arg, code) == (0, 0, 0)), "source column count"
    )
    directory = at + 24
    start = directory
    if code <= 64:
        payload = columns.space(n, code)
    elif code == 65:
        require(n >= 2 and arg + n - 1 <= columns.MAX, "source unit extent")
        payload = 0
    else:
        require(134 <= code <= 138, "source column type")
        start += 16 * (1 + ((n - 1) >> (code - 128)))
        payload = 8 * arg
    tail = start + payload
    require(tail <= end, "column overflow")
    return cls(image, n, arg, code, directory, start, tail - directory), tail


class Source:
    """Matched byte-tight SEG control. Paged or unit runs are addressed directly."""

    codec = Tight

    def __init__(self, image, p):
        n, at, end = extent(image, p)
        tag, parts, rows, key, count, g, version = unpack(
            "<8s6Q", image.read("headers", at, 56)
        )
        require(
            (tag, parts, rows, key, count, version) == (b"TLRECT02", 1, n, p, n, 3)
            and 0 < g <= n,
            "aligned source",
        )
        self.n, self.g, self.p = n, g, p
        self.s, at = column(image, at + 56, end, n, self.codec)
        self.f, at = column(image, at, end, n, self.codec)
        self.e, at = column(image, at, end, g, self.codec)
        self.v, at = column(image, at, end, n, self.codec, True)
        self.o, at = column(image, at, end, g, self.codec)
        require(at + 72 == end, "singleton extent")
        unit = 65 if g > 1 else 0
        require(
            unpack("<9Q", image.read("headers", at, 72))
            == (g, 0, unit, g, 1, unit, 0, 0, 0),
            "singleton",
        )

    def slot(self, i):
        return self.v[i] if self.v.n else i

    def at(self, order, i):
        slot = self.slot(i) if order == "pos" else i
        return self.s[slot], self.p, self.o[self.f[slot]]

    def start(self, x):
        return self.e[x - 1] if x else 0

    def degree(self, x):
        return self.e[x] - self.start(x)

    def lookup(self, o):
        x = bisect_left(self.o, o)
        return x if x < self.g and self.o[x] == o else None

    def select(self, x, k):
        i = self.start(x) + k
        require(k >= 0 and i < self.e[x], "occurrence extent")
        return self.slot(i)

    def rank(self, x, i):
        first, end = self.start(x), self.e[x]
        if not self.v.n:
            return max(0, min(i, end) - first)
        if i == 0 or i == self.n:
            return 0 if not i else end - first
        return bisect_left(self.v, i, first, end) - first

    def interval(self, o, lo, hi):
        x = self.lookup(o)
        if x is None:
            return x, 0, 0
        return x, self.rank(x, lo), self.rank(x, hi)

    def member(self, s, o):
        lo = bisect_left(self.s, s)
        hi = bisect_right(self.s, s, lo)
        if lo == hi:
            return False
        x = self.lookup(o)
        if x is None:
            return False
        i = bisect_left(self.f, x, lo, hi)
        return i < hi and self.f[i] == x


class Oracle(Source):
    """Original word decoder. Check POS labels, independently scan short outer windows."""

    codec = Legacy

    def rank(self, x, i):
        base, end = self.start(x), self.e[x]
        # Count PSO positions strictly less than i. Prove the cut locally
        # against the already authenticated monotone inverse posting.
        k = bisect_right(range(end - base), i - 1, key=lambda j: self.slot(base + j))
        if k:
            require(self.slot(base + k - 1) < i, "lower rank witness")
        if k < end - base:
            require(self.slot(base + k) >= i, "upper rank witness")
        return k

    def select(self, x, k):
        j = self.start(x) + k
        require(k >= 0 and j < self.e[x], "oracle occurrence")
        i = self.slot(j)
        require(self.f[i] == x, "oracle select identity")
        return i

    def at(self, order, i):
        if order == "pso":
            return self.s[i], self.p, self.o[self.f[i]]
        x = bisect_right(self.e, i)
        slot = self.slot(i)
        require(self.f[slot] == x, "source inverse identity")
        return self.s[slot], self.p, self.o[x]

    def member(self, s, o):
        x = self.lookup(o)
        if x is None:
            return False
        first, end = self.start(x), self.e[x]

        def subject(k):
            return self.s[self.slot(k)]

        i = bisect_left(range(first, end), s, key=subject)
        return first + i < end and subject(first + i) == s

    def local(self, o, lo, hi):
        require(0 <= lo <= hi <= self.n and hi - lo <= 127, "literal window")
        return [i for i in range(lo, hi) if self.o[self.f[i]] == o]

    def star(self, b, o, lo, hi, k):
        positions = self.local(o, lo, hi)
        x = b.lookup(o)
        degree = 0 if x is None else b.degree(x)
        total = len(positions) * degree
        if k >= total:
            return dict(count=total, answer=None)
        slot = b.slot(b.start(x) + k % degree)
        require(b.f[slot] == x, "inner inverse identity")
        return dict(count=total, answer=(self.s[positions[k // degree]], o, b.s[slot]))
