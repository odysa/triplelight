"""Trace the exact immutable offsets of one lookup, outside the worker."""

from collections import Counter
from functools import lru_cache
from typing import NamedTuple

from . import role_regret_profile as baseline, role_selective_table as selective
from .role_costs import require
from .role_prices import digest


PIN = {"clipped": digest(b""), "safe": baseline.table.SHA256,
       "aligned": selective.ALIGNED_SHA, "dense": selective.DENSE_SHA}
# Every row owns one entry per allowed live span. Accumulate offsets instead
# of duplicating either closed-form triangular address in the worker.
SAFE = {n: 2*sum(j-2 for j in range(3, n)) for n in range(3, 129)}
CODES = {n: sum(j-9 for j in range(11, n)) for n in range(11, 129)}


class Path(NamedTuple):
    pivots: tuple
    reads: tuple
    scheduled: bool

    def count(self, width):
        boundary = sum(i == 0 or i == width-1 for i in self.pivots)
        return boundary, len(self.pivots)-boundary


def clipped(n, m, y):
    """Keep only original interior comparisons still needed after testing the ends."""
    if y <= 1:
        return (0,)
    before = [0, m-1]
    if y >= 2*m-1:
        return tuple(before)
    lo, hi = 1-(n-m), m-1
    while lo < hi:
        k = (lo+hi)//2
        if k > 0:
            before.append(k)
        if 2*k+1 == y:
            break
        if 2*k+1 < y:
            lo = k+1
        else:
            hi = k
    return tuple(before)


def generate(arm):
    if arm == "clipped":
        return b""
    if arm == "safe":
        return baseline.table.generate()
    pool, _ = selective.model.shapes()
    return selective.encode(pool, arm == "dense")


class Book:
    def __init__(self, arm, payload):
        require(arm in PIN and digest(payload) == PIN[arm], "different immutable table")
        self.arm = arm
        self.payload = payload
        self.lookup = lru_cache(maxsize=32768)(self._lookup)

    def _lookup(self, n, m, y):
        require(3 <= m <= n <= 128 and 0 <= y <= 2*m, "invalid search shape")
        visited = []
        pivots = []

        def read(kind, offset, size):
            require(0 <= offset <= len(self.payload)-size, "out of bounds")
            visited.append((kind, offset, size))
            return int.from_bytes(self.payload[offset:offset+size], "little")

        if self.arm == "safe":
            node = read("root", SAFE[n]+2*(m-3), 2)
        elif self.arm != "clipped" and n >= 11 and 9 <= m < n:
            node = read("code", CODES[n]+m-9, 1)-1
            if node < 0:
                return Path(clipped(n, m, y), tuple(visited), False)
        else:
            return Path(clipped(n, m, y), (), False)

        lo, hi = 0, m
        local = True
        while lo < hi:
            width = hi-lo
            if self.arm == "safe":
                require(node > 0, "premature empty subtree")
                data = read("node", 16002+5*node, 5)
                p, left, right = data & 255, (data >> 8) & 65535, data >> 24
            elif self.arm == "aligned":
                if local:
                    node += read("directory", 7142+2*width, 2)
                data = read("node", 7400+4*node, 4)
                p, left, right = data & 127, data >> 16, (data >> 7) & 511
            else:
                row = read("directory", 7139+3*width, 3)
                data = read("node", 7526+3*((row & 65535)+node), 3)
                p = ((row >> 16)+(data & 63)) % width
                left, right = (data >> 6) & 511, data >> 15
            i = lo+p
            require(i < hi, "invalid decoded rank")
            pivots.append(i)
            if y < 2*i+1:
                hi, node, local = i, left, False
            elif y > 2*i+1:
                lo, node, local = i+1, right, True
            else:
                break
        require(y % 2 == 0 and lo == hi == y//2 or
                y % 2 == 1 and 2*pivots[-1]+1 == y, "wrong equality or gap")
        return Path(tuple(pivots), tuple(visited), True)

    def measure(self, sample):
        """Apply multiplicities after inspecting complete rank paths and record reads."""
        counts, addresses = Counter(), set()
        rows = iter(map(int, sample.split()))
        for n, m, y, d, f, copies in zip(*(rows,)*6, strict=True):
            require(copies > 0, "empty frequency")
            counts.update(calls=copies, dynamic=d*copies, finger=f*copies)
            if not n:
                require(y == 0 and 0 <= f <= m <= 2 and f <= d, "short suffix")
                counts["comparisons"] += f*copies
                continue
            path = self.lookup(n, m, y)
            low, inside = path.count(m)
            price = low+inside
            require(price <= d and (self.arm == "clipped" or price <= f+2), "missed budget")
            counts["comparisons"] += low*copies
            counts["probes"] += inside*copies
            counts["roots"] += path.scheduled*copies
            for kind, offset, size in path.reads:
                counts[kind] += copies
                counts["logical_bytes"] += size*copies
                addresses.add((offset, size))
        fields = dict(bytes=len(self.payload), nodes=counts["node"], roots=counts["roots"],
                      logical_bytes=counts["logical_bytes"])
        if self.arm in ("aligned", "dense"):
            fields.update(codes=counts["code"], directories=counts["directory"])
        pressure = {k: counts[k] for k in ("comparisons", "probes")}
        return pressure, fields, addresses, counts


def references(arm, payload):
    """Check every equality and gap on every scheduled physical span."""
    book = Book(arm, payload)
    data = Counter()
    addresses = set()
    for n in range(3, 129):
        for m in range(3, n+1):
            d, f, c = baseline.paths(n, m)
            data["spans"] += 1
            for y in range(2*m+1):
                path = book.lookup(n, m, y)
                value = len(path.pivots)
                a = 3 if y == 0 and n > m else baseline.gap(d, y+2*(n-m))
                b, z = baseline.gap(f, y), baseline.gap(c, y)
                require(len(clipped(n, m, y)) == z and value <= a, "invalid projection")
                if arm != "safe":
                    require(value <= z+2, "missed clipped budget")
                if arm != "clipped":
                    require(value <= b+2, "missed finger budget")
                for _, off, size in path.reads:
                    addresses.add((off, size))
                data["requests"] += 1
                data["scheduled"] += int(path.scheduled)
                data["comparisons"] += value
                data["endpoints"] += path.count(m)[0]
                data["logical_bytes"] += sum(v[2] for v in path.reads)
    data["distinct_bytes"] = sum(size for _, size in addresses)
    return data


if __name__ == "__main__":
    from argparse import ArgumentParser
    import json
    from pathlib import Path as File
    p = ArgumentParser(description=__doc__)
    p.add_argument("arm", choices=PIN)
    p.add_argument("--table", type=File)
    args = p.parse_args()
    raw = args.table.read_bytes() if args.table else generate(args.arm)
    print(json.dumps(references(args.arm, raw), sort_keys=True))
