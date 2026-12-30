"""Independent miniature encoder for the fixture's V5 term IDs and TLSEG001 image."""
from itertools import groupby
from struct import pack


def words(*numbers):
    return pack("<" + "Q" * len(numbers), *numbers)


def fields(values):
    base = min(values)
    width = (max(values) - base).bit_length()
    payload = sum((v - base) << (i * width) for i, v in enumerate(values))
    return base, width, payload.to_bytes(8 * ((len(values) * width + 63) // 64), "little")


def column(values):
    n = len(values)
    if not n:
        return words(0, 0, 0)
    if n >= 2 and all(v == values[0] + i for i, v in enumerate(values)):
        return words(n, values[0], 65)
    base, width, raw = fields(values)
    best = words(n, base, width) + raw
    for shift in range(6, 11):
        descriptors = bytearray()
        payload = bytearray()
        size = 1 << shift
        for start in range(0, n, size):
            part = values[start:start + size]
            base, width, raw = fields(part)
            line = [v - i for i, v in enumerate(part)]
            if min(line) >= 0 and (max(line) - min(line)).bit_length() < width:
                base, width, raw = fields(line)
                width |= 128
            descriptors += words(base, (len(payload) // 8 << 8) | width)
            payload += raw
        encoded = words(n, len(payload) // 8, 128 + shift) + descriptors + payload
        if len(encoded) < len(best):
            best = encoded
    return best


def image(pso):
    data = bytearray()
    directory = bytearray()
    for predicate, rows in groupby(pso, key=lambda row: row[0]):
        _, subjects, objects = zip(*rows)
        anchors = sorted(set(objects))
        ranks = [anchors.index(v) for v in objects]
        inverse = sorted(range(len(ranks)), key=ranks.__getitem__)
        if ranks == sorted(ranks):
            inverse = []
        n, k = len(subjects), len(anchors)
        ends = [sum(v <= key for v in objects) for key in anchors]
        start = len(data)
        data += b"TLRECT02" + words(1, n, predicate, n, k, 3)
        for stream in (subjects, ranks, ends, inverse, anchors, range(k), range(1, k+1), []):
            data += column(stream)
        directory += words(predicate, n, start, len(data) - start)
    return bytes(data + directory + b"TLSEG001" + words(len(directory) // 32, len(pso), len(data)))


def expected(graph):
    # This unified dictionary ranks all term spellings together, then adds a kind tag.
    terms = dict.fromkeys(t for row in graph for t in row)
    tag = {"<": 1, "_": 2, '"': 3}
    ids = {t: (tag[t[0]] << 60) | i for i,t in enumerate(sorted(terms))}
    pso = sorted((ids[p],ids[s],ids[o]) for s,p,o in graph)
    pos = sorted((p,o,s) for p,s,o in pso)
    return {
        "terms.tsv": "".join(f"{ids[t]}\t{t}\n" for t in terms).encode(),
        "PSO": b"".join(words(*row) for row in pso),
        "POS": b"".join(words(*row) for row in pos),
        "graph.seg": image(pso),
    }
