"""Tiny independent writer. Never accepts external data or runs the scanner."""

from bisect import bisect_left
from itertools import accumulate
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wire
from access import Reader, star

U = (1 << 64) - 1


def words(*args):
    return b"".join(x.to_bytes(8, "little") for x in args)


def bits(value, n):
    if value < 0 or value.bit_length() > n:
        raise ValueError("test packing overflow")
    return value.to_bytes(8 * ((n + 63) // 64), "little")


def vector(items, w):
    data = bytearray()
    value = used = 0
    for item in items:
        if not 0 <= item < (1 << w):
            raise ValueError("bad field")
        value |= item << used
        used += w
        while used >= 8:
            data.append(value & 255)
            value >>= 8
            used -= 8
    if used:
        data.append(value)
    data.extend(bytes((-len(data)) % 8))
    return bytes(data)


def axis(a, paged):
    if len(a) > 1 and all(v == a[0] + j for j, v in enumerate(a)):
        return words(len(a), a[0], 65)
    if not paged:
        base = min(a)
        w = (max(a) - base).bit_length()
        return words(len(a), base, w) + vector([v - base for v in a], w)
    directory = data = b""
    for i in range(0, len(a), 64):
        page = a[i : i + 64]
        step = int(all(u < v for u, v in zip(page, page[1:])))
        ds = [v - page[0] - step * j for j, v in enumerate(page)]
        w = max(ds).bit_length()
        directory += words(page[0], w + 128 * step + 256 * (len(data) // 8))
        data += vector(ds, w)
    return words(len(a), len(data) // 8, 134) + directory + data


def frame(p, rows, mode, paged, b=9, r=64):
    n = len(rows)
    block = 1 << b
    q = (n + block - 1) // block
    objects = sorted({o for _, o in rows})
    g = len(objects)
    labels = [objects.index(o) for _, o in rows]
    posts = [[] for _ in objects]
    for i, x in enumerate(labels):
        posts[x].append(i)
    ends = list(accumulate(map(len, posts)))
    top = sorted(sorted(range(g), key=lambda x: (-len(posts[x]), x))[:3])
    walk = []
    h = value = 0
    for x, posting in enumerate(posts):
        if x and x % r == 0:
            walk.append(h)
        d = len(posting)
        values = (
            [i // block for i in posting]
            if d < q
            else [bisect_left(posting, j * block) for j in range(1, q)]
        )
        if values:
            limit = max(d, q - 1)
            w = (limit // len(values)).bit_length() - 1
            for i, v in enumerate(values):
                value |= (v % (1 << w)) << (h + i * w)
                value |= 1 << (h + len(values) * w + i + (v >> w))
            h += len(values) * (w + 1) + (limit >> w)
    tag = 65 if g > 1 else 0
    data = (
        b"TLRECT02"
        + words(1, n, p, n, g)
        + b"COARSE01TLBLK001"
        + words(ord(mode), b, r, *top, *([U] * (3 - len(top))), h)
    )
    data += b"".join(axis(v, paged) for v in ([s for s, _ in rows], ends, objects))
    data += words(g, 0, tag, g, 1, tag, 0, 0, 0) + bits(value, h) + words(*walk)
    if mode == "F":
        return data + vector(labels, (g - 1).bit_length())
    if mode == "H":
        roots = [1 + top.index(x) if x in top else 0 for x in labels]
        tail = [x - bisect_left(top, x) for x in labels if x not in top]
        return (
            data
            + vector([roots[: j * block].count(0) for j in range(1, q)], 32)
            + vector(roots, 2)
            + vector(tail, (g - 4).bit_length())
        )
    slabs = [labels[i : i + block] for i in range(0, n, block)]
    samples = [sum(y < x for y in slab) for x in range(r, g, r) for slab in slabs]
    slots = [i for slab in slabs for i in sorted(range(len(slab)), key=slab.__getitem__)]
    return data + vector(samples, b + 1) + vector(slots, b)


def image(inputs):
    data = index = b""
    rows = 0
    for p, edges, mode, paged, *extra in inputs:
        raw = frame(p, edges, mode, paged, *extra)
        index += words(p, len(edges), len(data), len(raw))
        data += raw
        rows += len(edges)
    return data + index + b"TLCRS001" + words(len(inputs), rows, len(data))


def sample():
    return sorted(
        {(i // 3, 10**17 + ((i % 79) + (80 if 521 <= i < 970 else 0)) * 31) for i in range(1152)}
        | {(i, 0) for i in range(0, 384, 4)}
        | {(0, 7), (202, 5), (U, U)}
    )


def probe(raw, fn, limit=32 << 20):
    with tempfile.TemporaryFile() as f:
        f.write(raw)
        f.flush()
        return fn(wire.Image(f.fileno(), limit=limit))


class Access(unittest.TestCase):
    def test_ordinals(self):
        for rows in ([(0, U)], [(j, j * 3) for j in range(1, 5)], sample()):
            for mode in "FIH":
                if mode == "H" and len(rows) < 4:
                    continue
                for paged in (False, True):
                    data = image([(U, rows, mode, paged)])

                    def verify(img):
                        a = Reader(img, U)
                        reverse = sorted(rows, key=lambda e: e[::-1])
                        objects = sorted({o for _, o in rows})
                        n = len(rows)
                        for i in sorted(
                            {
                                min(j, n - 1)
                                for j in (0, 1, 2, 3, 63, 64, 510, 511, 512, 513, 1023, 1024, n - 1)
                            }
                        ):
                            for order, expected in (("pso", rows), ("pos", reverse)):
                                s, o = expected[i]
                                self.assertEqual(a.at(order, i), (s, U, o))
                            x = objects.index(rows[i][1])
                            rank = sum(o == rows[i][1] for _, o in rows[:i])
                            self.assertEqual(a.rank(x, i), rank)
                            self.assertEqual(a.rank(x, i + 1), rank + 1)
                            self.assertEqual(a.select(x, rank), i)

                    probe(data, verify)

    def test_star_and_range(self):
        outer = sample()
        inner = [(s, 0) for s in range(4)] + [(8, 9), (9, 13), (10, 15)]
        data = image([(3, outer, "I", True), (7, inner, "H", False)])

        def verify(img):
            a, b = Reader(img, 3), Reader(img, 7)
            for s, o in ((0, 0), (0, 9), (8, 9), (9, 9), (255, 12), (0, U), (U, U)):
                self.assertEqual(a.member(s, o), (s, o) in outer)
                self.assertEqual(b.member(s, o), (s, o) in inner)
            for center in (0, 9, 10):
                expected = [(s, o, t) for s, o in outer[480:1080] for t, u in inner if center == o == u]
                for rank in sorted({0, len(expected) // 2, max(len(expected) - 1, 0), len(expected)}):
                    self.assertEqual(
                        star(a, b, center, 480, 1080, rank),
                        dict(
                            count=len(expected), answer=expected[rank] if rank < len(expected) else None
                        ),
                    )
            self.assertEqual(star(b, b, 0, 0, len(inner), 11), dict(count=16, answer=(2, 0, 3)))
            self.assertEqual(star(b, b, 0, 0, len(inner), 1 << 64), dict(count=16, answer=None))

        probe(data, verify)

    def test_accounting(self):
        rows = sample()
        data = image([(i, rows, mode, True) for i, mode in enumerate("FHI")])
        visited = []

        def measured(fd, n, at):
            visited.append((at, n))
            return os.pread(fd, n, at)

        def verify(img):
            with patch.object(wire, "pread", measured):
                Reader(img, 2).at("pos", 512)
            bill = img.report()
            self.assertEqual(bill["bytes"], sum(n for _, n in visited))
            self.assertEqual(bill["pread_calls"], len(visited))
            self.assertEqual(sum(bill["by_region"].values()), bill["bytes"])
            for u in (4096, 16384):
                pages = {i // u for at, n in visited for i in range(at, at + n)}
                self.assertEqual(bill[str(u)]["distinct"], len(pages))
                self.assertEqual(
                    bill[str(u)]["file_bytes"], sum(min(u, len(data) - i * u) for i in pages)
                )

        probe(data, verify)

    def test_guards(self):
        data = image([(42, [(0, 0)], "F", False)])
        for changed in (data[:-1], b"X" + data, data[:80] + words(3) + data[88:]):
            with self.assertRaises(ValueError):
                probe(changed, lambda img: Reader(img, 42))
        for op in (
            lambda img: Reader(img, 1),
            lambda img: Reader(img, 42).select(0, 1),
            lambda img: Reader(img, 42).at("pos", -1),
            lambda img: Reader(img, 42).rank(1, 1),
        ):
            with self.assertRaises(ValueError):
                probe(data, op)
        with self.assertRaisesRegex(ValueError, "budget"):
            probe(data, lambda img: Reader(img, 42), 64)


if __name__ == "__main__":
    unittest.main()
