"""Check every persisted subtree against the source outside the timed process."""
from collections import namedtuple
from operator import itemgetter
import struct

import band_model
import overlap_model
from panel import require
from grid_model import ceiling, episodes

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


def adaptive(source,n,k,mode,cuts):
    """Reproduce each stopping decision from raw rows and the declared schedule."""
    used=0
    if mode in overlap_model.MODES:
        cuts.update(direct=0,unordered=0,unordered_rows=0)
    for e,count,r in episodes(ceiling(n,k),mode in ("online","rolling","dynamic","sliding")):
        cuts["epochs"] += 1
        while count:
            window, labels = [], set()
            m = 0
            while count:
                take = min(count,r)
                rows = list(TRIPLE.iter_unpack(source.read(24*k*take)))
                labels.update(row[1] for row in rows)
                window.extend(rows)
                m += take
                count -= take
                if m*m >= e*min(r,len(labels)):
                    break
            require(len(window) > k*(m-1), "truncated source")
            fallback = len(labels) > r
            g = min(m,r,len(labels))
            h = g if fallback else 1
            cuts["windows"] += 1
            cuts["largest"] = max(m,cuts["largest"])
            cuts["groups"] += g
            cuts["mixed"] += h
            cuts["extra"] += g-h
            cuts["fallback"] += int(fallback)
            window.sort(key=itemgetter(1,2,0))
            start=used
            used+=m
            if mode in overlap_model.MODES and fallback:
                yield from overlap_model.repartition(window,k,r,start,cuts)
                continue
            if mode in (*band_model.MODES,*overlap_model.MODES):
                yield from band_model.repartition(window,k,r,fallback,cuts,mode in band_model.ELASTIC)
                continue
            cuts["ops_rows"] += len(window) if fallback else 0
            for i in range(0,len(window),r*k):
                band = window[i:i+r*k]
                if fallback:
                    band.sort(key=itemgetter(2,1,0))
                for j in range(0,len(band),k):
                    yield band[j:j+k]


def validate(raw, image, rows, width, leaves=None, factor=0, mode="fixed"):
    nodes = objects = 0
    leaf_count = (rows + width - 1) // width
    height = 0
    while 64**height < leaf_count:
        height += 1

    with raw.open("rb") as source, image.open("rb") as file:
        cuts = dict(epochs=0, windows=0, largest=0, groups=0, mixed=0, extra=0, fallback=0, ops_rows=0)
        dynamic = mode != "fixed"
        strips = adaptive(source,rows,width,mode,cuts) if dynamic else physical(source,width,factor)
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
                require(parts==len({p for _,p,_ in values}),"strip vocabulary")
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
        tag = b"TLGRID01" if factor or dynamic else b"TLPAGE01"
        require(struct.unpack("<8sQI", block(extent, 28)) == (tag, rows, width), "footer")
        if rows:
            visit(0, extent, rows, height)
        else:
            require(extent == 0, "nonempty tree")
        require(next(strips,None) is None and not source.read(1) and objects == rows, "row coverage")
    audit = dict(nodes=nodes, windows=leaf_count, rows=objects)
    if dynamic:
        audit["cuts"] = cuts
    return audit
