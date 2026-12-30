"""Sample addresses determined only by posting ends. The builder reads only coarse."""

from array import array
from collections import Counter
from hashlib import sha256
from itertools import repeat
import os
from struct import Struct, pack, unpack
import sys

from registry import access, require, wire

STRIDE = 64
STEP = 1024
HEAD = Struct("<8s32s3Q")
MAGIC = b"TLHINT01"


def eligible(n, mode):
    return n > 512 and mode in ("F", "H")


def space(n, g, mode, b):
    if not eligible(n, mode):
        return (0, 0)
    samples = ((2 * g + n // STRIDE) * (n - 1).bit_length() + 7) // 8
    cold = 4 * ((n - 1) // STEP) if mode == "H" and (1 << b) > STEP else 0
    return samples, cold


def layout(rows):
    ptr = [HEAD.size + 8 * (len(rows) + 1)]
    address = zeros = frames = selected = 0
    for r in rows:
        size, h = space(r["n"], r["g"], r["mode"], r["b"])
        address += size
        zeros += h
        if size:
            frames += 1
            selected += r["n"]
        ptr.append(ptr[-1] + size + h)
    return ptr, dict(
        header=HEAD.size,
        offsets=8 * len(ptr),
        slots=address,
        cold=zeros,
        total=ptr[-1],
        frames=frames,
        selected=selected,
    )


def frame_start(x, end_before):
    return 2 * x + end_before // STRIDE


def occurrence(i, count, d):
    return i * (d - 1) // (count - 1)


class Directory(wire.Image):
    """Capture the ordinal returned by the existing metered predicate search."""

    index = None

    def read(self, kind, at, n):
        raw = super().read(kind, at, n)
        if kind == "directory":
            if at == self.size - 32:
                _, self.frames, _, self.footer = unpack("<4Q", raw)
            else:
                self.index = (at - self.footer) // 32
        return raw


class Hints:
    """One immutable per-frame directory entry and demand-read sample values."""

    def __init__(self, image, signature, frame, index):
        magic, tag, count, stride, step = HEAD.unpack(image.read("hint_header", 0, HEAD.size))
        require((magic, tag, stride, step) == (MAGIC, signature, STRIDE, STEP), "grid version")
        require(0 <= index < count, "grid index")
        self.image = image
        self.n = frame.n
        self.w = (self.n - 1).bit_length()
        self.at, end = unpack("<QQ", image.read("hint_offsets", HEAD.size + 8 * index, 16))
        size, cold = space(frame.n, frame.g, frame.mode, frame.b)
        require(
            HEAD.size + 8 * (count + 1) <= self.at < end <= image.size
            and end == self.at + size + cold,
            "grid span",
        )
        self.slots = wire.Lane(
            image, "hint_slots", self.at, (2 * frame.g + self.n // STRIDE) * self.w
        )
        self.zeros = wire.Lane(image, "hint_cold", self.at + size, cold * 8)

    def axis(self, x, a, z):
        return Grid(self, frame_start(x, a), frame_start(x + 1, z), z - a)


class Grid:
    def __init__(self, hints, left, right, d):
        self.h, self.left = hints, left
        self.c, self.d = right - left, d
        require(self.c >= 2 and d > 0, "sample dimensions")

    def index(self, k):
        """First sample whose occurrence is >= k. Returns c if none."""
        if k == 0:
            return 0
        if k >= self.d:
            return self.c
        return 1 + (k * (self.c - 1) - 1) // (self.d - 1)

    def ordinal(self, t):
        return occurrence(t, self.c, self.d)

    def batch(self, a, b):
        require(0 <= a < b <= self.c and b - a <= 128, "sample batch")
        at, w = self.left + a, self.h.w
        raw = self.h.slots.slice(at * w, (b - a) * w)
        out = [
            (self.ordinal(t), wire.field(raw, (at * w) % 8 + (t - a) * w, w))
            for t in range(a, b)
        ]
        require(
            out[-1][1] < self.h.n
            and all(
                (r == y and p == q) or (r < y and p < q) for (r, p), (y, q) in zip(out, out[1:])
            ),
            "grid order",
        )
        return out

    def select(self, k):
        """Return a slot or open gap as (start,stop,first occurrence,mass)."""
        a = self.index(k)
        if self.ordinal(a) == k:
            return self.batch(a, a + 1)[0][1]
        (lr, lo), (hr, hi) = self.batch(a - 1, a + 1)
        require(lr < k < hr and hr - lr <= hi - lo, "sample bracket")
        return (lo + 1, hi, lr + 1, hr - lr - 1)

    def narrow(self, i, lo, hi, first, mass):
        """Rank before PSO slot i within one known histogram cell."""
        a, b = self.index(first), self.index(first + mass)
        left, right = (first - 1, lo - 1), (first + mass, hi)
        # Binary search batches, with only one final contiguous read.
        while b - a > 128:
            m = (a + b) // 2
            x, y = self.batch(m, m + 1)[0]
            if y < i:
                left, a = (x, y), m + 1
            else:
                right, b = (x, y), m
        if a < b:
            for x, y in self.batch(a, b):
                if y < i:
                    left = x, y
                else:
                    right = x, y
                    break
        lr, lower = left
        hr, upper = right
        require(
            lo - 1 <= lower < i <= upper <= hi and 1 <= hr - lr <= upper - lower, "rank bracket"
        )
        return lower + 1, upper, lr + 1, hr - lr - 1


class Builder:
    """Separate coarse reads for constructing advice, never for query reuse."""

    def __init__(self, fd):
        self.fd = fd
        self.size = os.fstat(fd).st_size
        self.calls = self.total = 0
        self.regions = Counter()

    def read(self, kind, at, n):
        require(0 <= at <= at + n <= self.size and n <= 1 << 20, "build read")
        if not n:
            return b""
        raw = os.pread(self.fd, n, at)
        require(len(raw) == n, "short build read")
        self.calls += 1
        self.total += n
        self.regions[kind] += n
        require(self.total <= 2 << 30 and self.calls <= 1_000_000, "build cap")
        return raw

    extent = wire.Image.extent


def chunks(lane, count, w):
    """Decode a bounded number of packed slots at a time."""
    if not w:
        yield from repeat(0, count)
        return
    mask = (1 << w) - 1
    shifts = tuple(range(0, 8 * w, w))
    table = [tuple((i >> j) & 3 for j in (0, 2, 4, 6)) for i in range(256)] if w == 2 else None
    for first in range(0, count, 65536):
        size = min(count - first, 65536)
        raw = lane.slice(first * w, size * w)
        if w == 2:
            for v in raw[: size // 4]:
                yield from table[v]
            if size % 4:
                yield from table[raw[-1]][: size % 4]
        elif w == 8:
            yield from raw
        else:
            for j in range(0, size // 8 * w, w):
                v = int.from_bytes(raw[j : j + w], "little")
                for s in shifts:
                    yield (v >> s) & mask
            if size % 8:
                v = int.from_bytes(raw[size // 8 * w :], "little")
                for s in shifts[: size % 8]:
                    yield (v >> s) & mask


def labels(f, zeros):
    if f.mode == "F":
        yield from chunks(f.main, f.n, f.w)
        return
    cold = chunks(f.tail, f.cold, f.tw)
    a, b, c = f.hot
    used = 0
    micro = f.block > STEP
    for i, code in enumerate(chunks(f.main, f.n, 2)):
        if micro and i and i % STEP == 0:
            zeros.append(used)
        if code:
            yield f.hot[code - 1]
        else:
            x = next(cold)
            x += x >= a
            x += x >= b
            x += x >= c
            used += 1
            yield x
    require(used == f.cold, "hot census")


def frame_samples(f):
    # Independent per-label counters. No POS inverse is opened or materialized.
    ends = array("I")
    for first in range(0, f.g, 4096):
        ends.extend(f.e.values(first, min(f.g, first + 4096)))
    require(ends[-1] == f.n and all(a < b for a, b in zip(ends, ends[1:])), "end census")
    start = array("I", [0])
    for x, z in enumerate(ends):
        start.append(frame_start(x + 1, z))
    slots = array("I", [0]) * start[-1]
    seen = array("I", [0]) * f.g
    next_rank = array("I", [0]) * f.g
    cursor = start[:-1]
    zeros = array("I")
    for i, x in enumerate(labels(f, zeros)):
        k = seen[x]
        seen[x] = k + 1
        if k != next_rank[x]:
            continue
        a, z = start[x], start[x + 1]
        count = z - a
        d = ends[x] - (ends[x - 1] if x else 0)
        pos = cursor[x]
        while pos < z and occurrence(pos - a, count, d) == k:
            slots[pos] = i
            pos += 1
        cursor[x] = pos
        next_rank[x] = occurrence(pos - a, count, d) if pos < z else d
    require(
        all(cursor[x] == start[x + 1] and seen[x] == next_rank[x] for x in range(f.g)),
        "grid cardinality",
    )
    scratch = 4 * sum(map(len, (ends, start, slots, seen, next_rank, cursor, zeros)))
    return slots, zeros, scratch


def packed(slots, w):
    """Stream packed samples in 64-bit little-endian words, unpadded per frame."""
    v = bits = 0
    raw = bytearray()
    for pos in slots:
        v |= pos << bits
        bits += w
        if bits >= 64:
            raw.extend((v & wire.MAX).to_bytes(8, "little"))
            v >>= 64
            bits -= 64
        if len(raw) >= 65536:
            yield raw
            raw.clear()
    raw.extend(v.to_bytes((bits + 7) // 8, "little"))
    yield raw


def build(fd, rows, signature, path):
    require(array("I").itemsize == 4, "requires 32-bit unsigned int")
    ptr, bill = layout(rows)
    require(bill["total"] <= 24 << 20, "advice budget")
    meter = Builder(fd)
    peak = 0
    h = sha256()
    with path.open("xb") as out:

        def put(data):
            require(out.write(data) == len(data), "hint write")
            h.update(data)

        put(HEAD.pack(MAGIC, signature, len(rows), STRIDE, STEP))
        put(pack("<" + "Q" * len(ptr), *ptr))
        for index, row in enumerate(rows):
            if ptr[index] == ptr[index + 1]:
                continue
            f = access.Reader(meter, row["p"])
            require(
                (f.n, f.g, f.mode, f.b) == (row["n"], row["g"], row["mode"], row["b"]),
                "grid source",
            )
            slots, zeros, scratch = frame_samples(f)
            peak = max(peak, scratch)
            for data in packed(slots, (f.n - 1).bit_length()):
                put(data)
            if sys.byteorder != "little":
                zeros.byteswap()
            put(zeros.tobytes())
            del slots, zeros
            require(out.tell() == ptr[index + 1], "frame bytes")
        require(out.tell() == bill["total"], "grid bytes")
        out.flush()
        os.fsync(out.fileno())
    return dict(
        space=bill,
        digest=h.hexdigest(),
        calls=meter.calls,
        read=meter.total,
        by_region=dict(meter.regions),
        max_array_payload=peak,
    )
