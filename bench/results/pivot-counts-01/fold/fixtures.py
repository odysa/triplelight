"""Tiny synthetic fixture writer for the offline tests. Never use it on large graphs."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from math import ceil
from struct import pack
import json

SEED = b"synthetic-manifest\n"
KEY = sha256(SEED).digest()


def seal(body):
    return body + sha256(body).digest()


def uleb(n):
    buf = bytearray()
    while n > 127:
        n, low = divmod(n, 128)
        buf.append(128 + low)
    return buf + bytes([n])


def save(root, name, artifact):
    body, meta = artifact
    meta["file_bytes"] = len(body) + 32
    paths = root/(name + ".bin"), root/(name + ".jsonl")
    paths[0].write_bytes(seal(body))
    paths[1].write_text(json.dumps(meta, separators=(",", ":")) + "\n")
    return paths


class Toy:
    def __init__(self, triples, key=KEY):
        graph = set(triples)
        self.n = len(graph)
        counts = Counter(p for _, p, _ in graph)
        self.labels = sorted(counts.items(), key=lambda p: (-p[1], p[0]))
        slots = {p: 2 * i for i, (p, _) in enumerate(self.labels)}
        self.width = 2 * len(slots)
        matrix = defaultdict(Counter)
        for s, p, o in graph:
            matrix[s][slots[p]] += 1
            matrix[o][slots[p] + 1] += 1
        self.rows = [matrix[n] for n in sorted(matrix)]
        self.header = key + pack("<Q", self.n)
        self.table = b"".join(pack("<QQ", *entry) for entry in self.labels)

    def meta(self, **fields):
        return dict(triples=self.n, complete=True, tracked=self.labels,
                    scanned_spo=self.n, scanned_osp=self.n, examined_predicates=len(self.labels),
                    peak_touched_features=max(map(len, self.rows), default=0), pivots=len(self.rows), **fields)

    def moments(self, bits=6):
        n = len(self.labels)
        populations = [0] * (3 * 2**bits)
        values = defaultdict(list)
        for row in self.rows:
            sides = {k % 2 for k in row}
            role = 2 if len(sides) == 2 else next(iter(sides))
            mask = sum(2**j for j, slot in enumerate([0, 1, 2, 3, 4, 6][:bits]) if row[slot])
            cell = role * 2**bits + mask
            populations[cell] += 1
            for slot, degree in row.items():
                values[(self.width + 2) * cell + slot].append(degree)
        buf = bytearray(b"TLPIVOT1" + self.header + pack("<HBH", n, bits, n) + self.table)
        for k in populations:
            buf.extend(pack("<Q", k))
        buf.extend(pack("<I", len(values)))
        for offset, ds in sorted(values.items()):
            buf.extend(pack("<IIIIQ", offset, len(ds), sum(ds), max(ds), sum(x*x for x in ds)))
        return buf, self.meta(kind="summary", cap=n, bits=bits, cells=populations, other=0,
                              matrix_bytes=48 * (self.width+2) * len(populations))

    def gram(self, cutoff, core=16):
        deferred = [row for row in self.rows if 0 < cutoff < len(row)]
        materialized = [row for row in self.rows if not 0 < cutoff < len(row)]
        width = self.width
        buf = bytearray(b"TLGRAM01" + self.header + pack("<HHHQ", cutoff, core, width//2,
                                                        len(deferred)) + self.table)
        postings = capacity = 0
        for slot in range(width):
            buf.extend(uleb(sum(row[slot]**2 for row in self.rows)))
            start = len(buf)
            last = cap = jumps = count = 0
            for pos, row in enumerate(deferred, 1):
                d = row[slot]
                if not d:
                    continue
                while cap < len(buf) - start + 20:
                    cap += max(cap // 2, 64)
                count += 1
                while jumps < count // 256:
                    jumps += max(jumps // 2, 4)
                buf.extend(uleb(2 * (pos - last) - (d == 1)))
                if d > 1:
                    buf.extend(uleb(d))
                last = pos
            capacity += cap + 16 * jumps
            postings += len(buf)-start
            buf.append(0)
        triangle = Counter()
        for row in materialized:
            for a, b in combinations(sorted(row), 2):
                triangle[b * width + a] += row[a] * row[b]
        buf.extend(uleb(len(triangle)))
        previous = 0
        tiles = set()
        for k, value in sorted(triangle.items()):
            buf.extend(uleb(k - previous))
            buf.extend(uleb(value))
            previous = k
            i, j = divmod(k, width)
            tiles.add((i // 64, j // 64))
        side = ceil(width / 64)
        matrix = 24 * (side * (side + 1) // 2) + 16 * side
        for i, j in tiles:
            possible = self.labels[32*i][1] * self.labels[32*j][1]
            matrix += 4096 * next(k for k in [1, 2, 4, 8, 16] if possible.bit_length() <= k * 8)
        def operations(rows):
            return sum(len(row) * (len(row)-1) // 2 for row in rows)
        return buf, self.meta(kind="gram", threshold=cutoff, core_mib=core,
                              core_bytes=104 * width + matrix + 2 * len(deferred) + capacity,
                              diagonal_products=sum(map(len, self.rows)), explicit_pairs=operations(materialized),
                              deferred_pairs=operations(deferred), deferred_pivots=len(deferred),
                              deferred_features=sum(map(len, deferred)), matrix_nonzero=len(triangle),
                              matrix_bytes=matrix, posting_bytes=postings)

    def projections(self):
        answers = [0] * 5
        for v in self.rows:
            a = sum(d for i, d in v.items() if i % 2 == 0)
            b = sum(v.values()) - a
            weight = sum((i+1)*d for i, d in v.items())
            for j, x in enumerate((len(v)*(len(v)-1)//2, a*a, b*b, a*b, weight*weight)):
                answers[j] += x
        return answers
