"""Generate one of two immutable encodings of the same three-budget policy."""

from argparse import ArgumentParser
import json
from pathlib import Path
import struct
import sys

from . import role_selective as model
from .role_costs import require
from .role_prices import digest


ROOTS = 7139
DIRECTORY = 7142
HEADER = DIRECTORY + 2*129
DENSE = ROOTS + 3*129
ALIGNED_SHA = "e9b2118f77219f3354715d7b143616b6dda5ab7512124a0e7fad11c311751a7e"
DENSE_SHA = "2dba54fa2d4c0ddd0e9574ee61a2c7f414a08c527cf5c4f7488266314c8ca670"


def biases(pool, by_width):
    """Cut each circular pivot alphabet at its first narrowest possible arc."""
    values = []
    for width, ids in enumerate(by_width):
        alphabet = {pool.nodes[i][0] for i in ids}
        if not alphabet:
            values.append(0)
            continue
        distance, start = min((max((x-u) % width for x in alphabet), u) for u in alphabet)
        require(distance < 64, "pivot needs more than six bits")
        values.append(start)
    return values


def encode(pool, dense):
    by_width = model.buckets(pool)
    start = biases(pool, by_width)
    offsets, local, pointer = [], {0: 0}, {0: 0}
    for ids in by_width:
        require(len(ids) <= 512, "child needs more than nine bits")
        offsets.append(len(pointer)-1)
        for i, key in enumerate(ids):
            local[key] = i
            pointer[key] = len(pointer)-1
    roots = [local[i]+1 if i else 0 for i in pool.roots]
    require(len(roots) == ROOTS and max(roots) <= 255, "root code")
    buf = bytearray(roots)
    if not dense:
        buf.extend(bytes(DIRECTORY-ROOTS))
    for w, at in enumerate(offsets):
        buf.extend(struct.pack("<H", at))
        if dense:
            buf.append(start[w])
    require(len(buf) == (DENSE if dense else HEADER), "directory size")
    for width, ids in enumerate(by_width):
        for key in ids:
            p, a, b = pool.nodes[key]
            if dense:
                step = (p-start[width]) % width
                code = step | (local[a] << 6) | (local[b] << 15)
                buf.extend(code.to_bytes(3, "little"))
            else:
                code = p | (local[b] << 7) | (pointer[a] << 16)
                buf.extend(struct.pack("<I", code))
    return bytes(buf)


class Table:
    def __init__(self, payload, dense):
        require(len(payload) == (49751 if dense else 63700), "table length")
        self.buf = payload
        self.dense = dense

    def root(self, n, m):
        if not model.possible(n, m):
            return None
        code = self.buf[model.address(n, m)]
        if not code:
            return None
        if self.dense:
            return code-1
        return struct.unpack_from("<H", self.buf, DIRECTORY+2*m)[0]+code-1

    def pivot(self, width, node):
        """Return pivot and successors. Ignore the child of an empty interval."""
        if self.dense:
            start, bias = struct.unpack_from("<HB", self.buf, ROOTS+3*width)
            z = DENSE+3*(start+node)
            code = int.from_bytes(self.buf[z:z+3], "little")
            p = bias+(code & 63)
            p -= width if p >= width else 0
            return p, (code >> 6) & 511, code >> 15
        code, = struct.unpack_from("<I", self.buf, HEADER+4*node)
        p = code & 127
        r = (code >> 7) & 511
        # A decoder can defer this lookup to a nonempty right descent.
        width_right = width-p-1
        if width_right:
            r += struct.unpack_from("<H", self.buf, DIRECTORY+2*width_right)[0]
        return p, code >> 16, r

    def preorder(self, n, m):
        node = self.root(n, m)
        if node is None:
            return b""
        pending = [(m, node)]
        order = bytearray()
        while pending:
            width, node = pending.pop()
            if width:
                p, a, b = self.pivot(width, node)
                require(0 <= p < width, "bad pivot")
                order.append(p)
                pending.extend(((width-p-1, b), (p, a)))
        return bytes(order)


def audit(pool, payload, dense):
    table = Table(payload, dense)
    offset = 0
    for n, m in model.spans():
        use = model.possible(n, m) and pool.roots[model.address(n, m)]
        limit = offset+m if use else offset
        require(table.preorder(n, m) == pool.series[offset:limit], (n, m, "different preorder"))
        offset = limit
    require(offset == len(pool.series), "incomplete preorder")
    fingerprint = digest(payload)
    require(fingerprint == (DENSE_SHA if dense else ALIGNED_SHA), "layout changed")
    return dict(sha256=fingerprint, bytes=len(payload))


def report(pool, profile, fixed, dense):
    by_width = model.buckets(pool)
    spans = biases(pool, by_width)
    offsets = [(pool.nodes[i][0]-spans[w]) % w for w, ids in enumerate(by_width) for i in ids]
    roots = set(pool.roots)
    largest = max(len(roots.intersection(ids)) for ids in by_width)
    return dict(**profile, roots=len(pool.roots), nodes=len(pool.codes),
                max_width_roots=largest, max_width_nodes=max(map(len, by_width)),
                max_pivot_code=max(offsets), order=digest(pool.series),
                aligned=audit(pool, fixed, False), dense=audit(pool, dense, True))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--layout", choices=("aligned", "dense"))
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    pool, profile = model.shapes()
    if args.layout is None:
        if args.check is not None:
            parser.error("select the expected layout")
        result = report(pool, profile, encode(pool, False), encode(pool, True))
        print(json.dumps(result, sort_keys=True, indent=2))
        return
    dense = args.layout == "dense"
    payload = encode(pool, dense)
    audit(pool, payload, dense)
    if args.check:
        require(args.check.read_bytes() == payload, "different bytes")
        print(digest(payload))
    else:
        sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
