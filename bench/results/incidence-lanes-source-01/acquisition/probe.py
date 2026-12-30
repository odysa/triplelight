"""Exact independent checks over a predeclared subset of real E axes."""
from collections import Counter
from io import BytesIO
from struct import unpack

from fixture import need
from model import ceildiv, bypass

CHECKED = "a_span a_fetches skipped_groups skipped_ones h_span h_values h_fetches".split()


def axis(raw, size):
    v = BytesIO(raw)
    n, base, code = unpack("<3Q", v.read(24))
    need(n == size, "sample count")
    if code == 65:
        need(not v.read(), "unit E")
        return list(range(base, base+n))
    if 0 <= code <= 64:
        length = size
        specs = [(base, code)]
    else:
        need(134 <= code <= 138, "sample encoding")
        length = 1 << (code-128)
        specs = [unpack("<2Q", v.read(16)) for _ in range(ceildiv(n, length))]
    start = v.tell()
    output = []
    for key, meta in specs:
        width = meta & 127
        step = (meta >> 7) & 1
        need(width <= 64 and (v.tell()-start)//8 == meta >> 8, "sample page")
        count = min(n-len(output), length)
        data = v.read(8*ceildiv(width*count, 64))
        need(len(data) == 8*ceildiv(width*count,64), "sample payload")
        mask = (1 << width)-1
        for j in range(count):
            off, shift = divmod(j*width, 8)
            value = int.from_bytes(data[off:off+9], "little") >> shift
            output.append(key+j*step+(value & mask))
    need(not v.read(), "trailing sample")
    return output


def predict(ends, q, b, stride, scan):
    degrees = [z-x for x,z in zip([0]+ends[:-1], ends, strict=True)]
    need(q>1 and all(d>0 for d in degrees), "E order")
    work = Counter(h_fetches=scan["h_fetches"])
    if not scan["cells"]:
        return work
    gone = bypass(degrees, b, q, stride, work)
    seen = set()
    offset = 0
    for x, d in enumerate(degrees):
        m, top = sorted((q-1, d))
        width = (top//m).bit_length()-1
        past = offset+m*(width+1)+(top >> width)
        words = range(offset//64, ceildiv(past,64))
        if x not in gone:
            work["h_values"] += m
            seen.update(words)
        else:
            work["h_fetches"] -= len(words)
        offset = past
    need(ceildiv(offset, 64) == scan["h_span"], "full H layout")
    work["h_span"] = len(seen)
    return work


def verify(blob, assignment, anchors):
    data = BytesIO(blob)
    count = labels = 0
    for i, row in enumerate(anchors):
        p, n, g, b = (row[k] for k in ("predicate", "n", "g", "b"))
        q = ceildiv(n, 1 << b)
        if i%97 or g>8192 or q==1:
            continue
        pid, size = unpack("<QQ", data.read(16))
        need(pid == p and size <= 24+16*g, "sample extents")
        ends = axis(data.read(size), g)
        need(ends[-1] == n, "sample mass")
        pred = predict(ends,q,b,assignment.geometry[p][1],assignment.previous[p])
        for k in CHECKED:
            need(row[k] == pred[k], f"sample {p} {k} predicted={pred[k]} actual={row[k]}")
        count += 1
        labels += g
    need(not data.read() and (count,labels)==(28,82815), "sample coverage")
    return dict(frames=count, labels=labels)
