"""Check every persisted subtree against the source outside the timed process."""
from collections import namedtuple
from operator import itemgetter
import struct

from panel import require

Descriptor = namedtuple("Descriptor", "length low high")
TRIPLE = struct.Struct("<QQQ")


def checksum(data):
    h = 0xcbf29ce484222325
    for b in data:
        h = ((h ^ b) * 0x100000001b3) & ((1 << 64)-1)
    return h


def physical(source, width, factor):
    """Regenerate strip membership from the strict SPO input independently."""
    group = width * (factor or 1)
    window = group * (factor or 1)
    while data := source.read(24 * window):
        require(len(data) % 24 == 0, "partial source triple")
        rows = list(TRIPLE.iter_unpack(data))
        if not factor:
            yield rows
            continue
        rows.sort(key=itemgetter(1,2,0))
        for i in range(0,len(rows),group):
            band = sorted(rows[i:i+group],key=itemgetter(2,1,0))
            for j in range(0,len(band),width):
                yield band[j:j+width]


def validate(raw, image, rows, width, leaves=None, factor=0):
    nodes = objects = 0
    leaf_count = (rows + width - 1) // width
    height = 0
    while 64**height < leaf_count:
        height += 1

    with raw.open("rb") as source, image.open("rb") as file:
        strips = physical(source,width,factor)
        def block(at, n):
            file.seek(at)
            data = file.read(n)
            require(len(data) == n and checksum(data[:-8]) == int.from_bytes(data[-8:], "little"),
                    "directory checksum")
            return data[:-8]

        def visit(first, total, n, h):
            nonlocal nodes, objects
            if h == 0:
                file.seek(first)
                tag, parts, count = struct.unpack("<8sIQ", file.read(20))
                require(tag == b"TLTILE01" and count == n and 0 < n <= width and parts, "window")
                values = next(strips, ())
                require(len(values) == n, "short source")
                axes = list(zip(*values))
                objects += n
                entry = Descriptor(total, tuple(map(min, axes)), tuple(map(max, axes)))
                if leaves is not None:
                    leaves.append((n, entry))
                return entry
            nodes += 1
            child_rows = width * 64**(h-1)
            count = (n+child_rows-1) // child_rows
            length = 56*count + 8
            start = first + total - length
            data = block(start, length)
            children = []
            for size, *ends in struct.iter_unpack("<7Q", data):
                require(0 < size <= start - first, "subtree length")
                desc = visit(first, size, min(child_rows, n), h-1)
                require(desc.low == tuple(ends[:3]) and desc.high == tuple(ends[3:]), "incorrect bounds")
                children.append(desc)
                first += size
                n -= min(child_rows, n)
            require(first == start and n == 0, "extent coverage")
            return Descriptor(total,
                              tuple(map(min, zip(*(d.low for d in children)))),
                              tuple(map(max, zip(*(d.high for d in children)))))

        extent = image.stat().st_size - 28
        tag = b"TLGRID01" if factor else b"TLPAGE01"
        require(struct.unpack("<8sQI", block(extent, 28)) == (tag, rows, width), "footer")
        if rows:
            visit(0, extent, rows, height)
        else:
            require(extent == 0, "nonempty tree")
        require(next(strips,None) is None and objects == rows, "row coverage")
    return dict(nodes=nodes, windows=leaf_count, rows=objects)
