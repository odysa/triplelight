"""Small data encoder for fixed, unit, paged and ragged TLSEG001 axes."""
import itertools
import struct
from collections import Counter


def words(*values):
    return struct.pack("<" + str(len(values)) + "Q", *values)


def pack(values, stride):
    base = min(v - i * stride for i, v in enumerate(values))
    deltas = [v - i * stride - base for i, v in enumerate(values)]
    width = max(deltas).bit_length()
    payload = sum(v << (i * width) for i, v in enumerate(deltas))
    return base, width, payload.to_bytes(((width * len(values) + 63) // 64) * 8, "little")


def column(values, shift=None):
    n = len(values)
    if not n:
        return words(0, 0, 0)
    if shift is not None:
        block = 1 << shift
        directory = bytearray()
        payload = bytearray()
        for i in range(0, n, block):
            part = values[i:i+block]
            stride = int(all(x < y for x, y in itertools.pairwise(part)))
            anchor, width, body = pack(part, stride)
            directory.extend(words(anchor, (len(payload) // 8 << 8) | stride << 7 | width))
            payload.extend(body)
        return words(n, len(payload) // 8, 128 + shift) + directory + payload
    if n > 1 and all(x == values[0] + i for i, x in enumerate(values)):
        return words(n, values[0], 65)
    base, width, body = pack(values, 0)
    return words(n, base, width) + body


def encode(predicate, edges, paged=False):
    n = len(edges)
    subjects, values = zip(*edges, strict=True)
    objects = sorted(set(values))
    g = len(objects)
    ranks = {obj: i for i, obj in enumerate(objects)}
    labels = [ranks[obj] for obj in values]
    inverse = sorted(range(n), key=labels.__getitem__)
    if inverse == list(range(n)):
        inverse = []
    counts = Counter(values)
    ends = list(itertools.accumulate(counts[obj] for obj in objects))
    axes = [subjects, labels, ends, inverse, objects, range(g), range(1, g+1), []]
    head = b"TLRECT02" + words(1, n, predicate, n, g, 3)
    return [head] + [column(x, (6+i) if paged and i < 5 else None)
                     for i, x in enumerate(axes)]


def image(packets):
    body = bytearray()
    directory = bytearray()
    rows = 0
    for predicate, n, packet in packets:
        directory.extend(words(predicate, n, len(body), len(packet)))
        body.extend(packet)
        rows += n
    return bytes(body + directory + b"TLSEG001" + words(len(packets), rows, len(body)))
