"""Tiny raw physical cases. Expected counts come from RDF sets alone."""

from collections import Counter
from itertools import groupby
from struct import pack
from cases import STRIDES, extra


def need(ok, message):
    if not ok:
        raise ValueError(message)


def words(*a):
    return pack(f"<{len(a)}Q", *a)


class Bits:
    def __init__(self):
        self.data = bytearray()
        self.value = self.shift = self.len = 0

    def put(self, value, width):
        need(0 <= value < 1 << width, "unrepresentable")
        self.value |= value << self.shift
        self.shift += width
        self.len += width
        if self.shift >= 64:
            self.data.extend(words(self.value & ((1 << 64) - 1)))
            self.shift -= 64
            self.value >>= 64

    def get(self):
        return bytes(self.data) + (words(self.value) if self.shift else b"")


def axis(values, shift):
    n = len(values)
    if n > 1 and all(x == values[0] + i for i, x in enumerate(values)):
        return words(n, values[0], 65)
    directory, body = bytearray(), bytearray()
    size = (1 << shift) if shift else n
    for at in range(0, n, size):
        group = values[at : at + size]
        start = group[0]
        step = int(bool(shift) and all(v >= start + j for j, v in enumerate(group)))
        deltas = [v - start - j * step for j, v in enumerate(group)]
        width = max(deltas).bit_length()
        directory.extend(words(start, width + 128 * step + (len(body) // 8) * 256))
        data = Bits()
        for delta in deltas:
            data.put(delta, width)
        body.extend(data.get())
        if not shift:
            return words(n, start, width) + body
    return words(n, len(body) // 8, 128 + shift) + directory + body


def record(h, values, high):
    if not values:
        return
    width = (high // len(values)).bit_length() - 1
    ones = {j + (x >> width) for j, x in enumerate(values)}
    for v in values:
        h.put(v % (1 << width), width)
    for j in range(len(values) + (high >> width)):
        h.put(int(j in ones), 1)


def cases():
    yield 1, [(2, 2), (3, 2), (4, 7)], 9, 0, "F"
    yield 2, [(1, 1)], 9, 0, "I"
    yield 3, [(4, 1), (4, 4), (4, 9), (5, 4), (6, 4), (6, 9)], 9, 0, "I"
    yield 5, [(1, t) for t in range(745)] + [(2, t) for t in range(109)], 9, 6, "I"
    yield 7, [(i // 3, i) for i in range(1541)], 9, 8, "I"
    yield 11, [(i, i + k) for i in range(370) for k in range(5)], 9, 7, "I"
    yield (
        13,
        [(i, k) for i in range(512) for k in range(2 if i < 256 else 4)],
        9,
        6,
        "I",
    )
    yield (
        17,
        [(i, 0) for i in range(2141)] + [(i, i + 1) for i in range(0, 2141, 3)],
        9,
        6,
        "I",
    )
    yield (
        19,
        [
            (s, (s * 19 + k * 7) % 1451)
            for s in range(280)
            for k in range(1371 if s == 160 else 1 + (s**3 + 4 * s) % 31)
        ],
        10,
        7,
        "I",
    )
    yield 23, [(x, t) for t in range(1561) for x in (0, 1 + t // 29)], 9, 6, "I"
    yield from extra()
    for mask in range(1, 512):
        yield 1000 + mask, [divmod(i, 3) for i in range(9) if mask >> i & 1], 9, 0, "I"


def encode(p, triples, b, shift, kind):
    s, y = zip(*triples, strict=True)
    n, step = len(s), 1 << b
    q = (n + step - 1) // step
    stride = STRIDES.get(p-(1 << 60), 64)
    targets = sorted(set(y))
    labels = {obj: i for i, obj in enumerate(targets)}
    g = len(targets)
    by_object = [[] for _ in range(g)]
    for i, obj in enumerate(y):
        by_object[labels[obj]].append(i)
    ends = []
    hot = sorted(sorted(range(g), key=lambda j: (-len(by_object[j]), j))[:3])
    hot.extend([(1 << 64) - 1] * (3 - len(hot)))
    hist, walk, samples, residual = (Bits() for _ in range(4))
    lanes = [[] for _ in range(q)]
    for x, posting in enumerate(by_object):
        d = len(posting)
        ends.append((ends[-1] if ends else 0) + d)
        if x and x % stride == 0:
            walk.put(hist.len, 64)
            if kind == "I":
                for lane in lanes:
                    samples.put(len(lane), b + 1)
        if d < q:
            record(hist, [i >> b for i in posting], q - 1)
        else:
            record(
                hist, [sum(i < cut * step for i in posting) for cut in range(1, q)], d
            )
        for i in posting:
            lanes[i >> b].append(i % step)
    if kind == "I":
        for lane in lanes:
            for i in lane:
                residual.put(i, b)
    else:
        for obj in y:
            residual.put(labels[obj], (g - 1).bit_length())
    header = pack(
        "<8s5Q8s8s7Q",
        b"TLRECT02",
        1,
        n,
        p,
        n,
        g,
        b"COARSE01",
        b"TLBLK001",
        ord(kind),
        b,
        stride,
        *hot,
        hist.len,
    )
    unit = 65 if g > 1 else 0
    axes = axis(s, shift) + axis(ends, shift) + axis(targets, shift)
    singleton = words(g, 0, unit, g, 1, unit, 0, 0, 0)
    return b"".join(
        [header, axes, singleton, hist.get(), walk.get(), samples.get(), residual.get()]
    )


def answer(triples):
    out = Counter(s for s, _ in triples)
    incoming = Counter(o for _, o in triples)
    total = sum(out[s] * incoming[o] for s, o in triples)
    if len(triples) <= 9:
        direct = sum(
            x == a and y == b
            for x, y in triples
            for a, _ in triples
            for _, b in triples
        )
        need(total == direct, "bag oracle")
    return total


def plan():
    entries, body = [], bytearray()
    truth = ["predicate\tn\tg\tanswer"]
    roster, graph = [], {}
    for p, raw, b, shift, kind in cases():
        p += 1 << 60
        triples = sorted(set(raw))
        need(len(triples) == len(raw), "duplicate input")
        frame = encode(p, triples, b, shift, kind)
        n, g = len(triples), len({obj for _, obj in triples})
        entries.append((p, n, len(body), len(frame)))
        body.extend(frame)
        truth.append(f"{p}\t{n}\t{g}\t{answer(triples)}")
        roster.append((p, n, g, b, kind))
        if kind == "I":
            graph[p] = triples
    at = len(body)
    for entry in entries:
        body.extend(words(*entry))
    body.extend(
        pack("<8s3Q", b"TLCRS001", len(entries), sum(e[1] for e in entries), at)
    )
    return bytes(body), ("\n".join(truth) + "\n").encode(), roster, graph, entries


def faults(image, entries):
    start = entries[1][2]
    center = entries[2][2]

    def change(at, value):
        return image[:at] + words(value) + image[at + 8 :]

    return {
        "extent": image[1:],
        "footer": change(len(image) - 32, 0),
        "order": change(len(image) - 32 * (len(entries) + 1), entries[1][0]),
        "frame": change(start, 0),
        "mode": change(start + 64, 300),
        "width": change(start + 72, 7),
        "stride": change(start + 80, 3),
        "hist_extent": change(start + 112, 4096),
        "axis": change(start + 120, 2),
        "ends": change(start + 120 + 24 + 8, 0),
        "short_inverse": change(start + entries[1][3] - 8, 1),
        "packed": change(center + 120 + 16, 72),
    }
