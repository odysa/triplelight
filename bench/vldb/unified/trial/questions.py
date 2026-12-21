"""Independent ID-stream reference for ordered access, joins and aggregates."""

import argparse
from bisect import bisect_left
from hashlib import sha256
from itertools import permutations
import json
from operator import itemgetter
from pathlib import Path
from random import Random
from struct import Struct

ORDERS = tuple(permutations(range(3)))
SPO = Struct("<QQQ")
FORMATS = (None, Struct("<Q"), Struct("<QQ"), SPO)
MAX = (1 << 64) - 1


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def rows_from(path):
    with path.open("rb") as stream:
        previous = None
        while block := stream.read(SPO.size * 8192):
            for t in SPO.iter_unpack(block):
                if previous is not None and previous > t:
                    raise ValueError("unsorted SPO")
                if previous != t:
                    yield t
                previous = t


def proof(rows):
    """Fixed width per operation. Hash the actual fields, retaining order."""
    h = sha256()
    fold = n = 0
    for row in rows:
        h.update(FORMATS[len(row)].pack(*row))
        n += 1
        for v in row:
            fold = (((fold << 7) | (fold >> 57)) + v) & MAX
    return dict(rows=n, sha256=h.hexdigest(), fold=fold, scalar=None)


def scalar(value):
    p = proof([(value & MAX, value >> 64)])
    p["scalar"] = str(value)
    return p


class Reference:
    """Only for manageable graphs. Release a full order before sorting the next."""

    def __init__(self, path, draws, seed):
        self.rows = list(rows_from(path))
        if not self.rows or draws < 1:
            raise ValueError("empty workload")
        rng = Random(seed)
        self.sample = rng.choices(self.rows, k=draws)
        self.questions = []
        self.answers = []
        self.posts = {}

    def add(self, op, args, expected, cohort):
        self.questions.append({op: args})
        self.answers.append(
            dict(slot=len(self.answers), op=op, cohort=cohort, **expected)
        )

    def ordered(self):
        for idx, order in enumerate(ORDERS):
            key = itemgetter(*order)
            records = sorted(self.rows, key=key)
            self.add("range", [idx, [], 0, None], proof(records), f"full-{idx}")
            for t in self.sample:
                a, b, c = key(t)
                lo = bisect_left(records, (a, b, 0), key=key)
                hi = bisect_left(records, (a, b, MAX + 1), key=key)
                at = bisect_left(records, (a, b, c), lo, hi, key=key)
                if records[at] != t:
                    raise ValueError("broken oracle")
                self.add("count", [idx, [a, b]], scalar(hi - lo), f"prefix2-{idx}")
                self.add("seek", [idx, [a, b], c], proof([t]), f"hit-{idx}")
                after = min(c + 1, MAX)
                k = bisect_left(records, (a, b, after), lo, hi, key=key)
                self.add(
                    "seek",
                    [idx, [a, b], after],
                    proof([records[k]] if k != hi else []),
                    f"successor-{idx}",
                )
                self.add(
                    "range",
                    [idx, [a, b], c, c + 4096 if c <= MAX - 4096 else None],
                    proof(r for r in records[at:hi] if key(r)[2] < c + 4096),
                    f"bounded-{idx}",
                )
                if idx in (0, 1, 5):
                    self.posts[idx, a, b] = [key(r)[2] for r in records[lo:hi]]
                if idx == 0:
                    self.add("contains", t, scalar(1), "present")
                    candidate = (t[0], t[1], t[2] ^ (1 << 63))
                    j = bisect_left(records, candidate)
                    hit = int(j < len(records) and records[j] == candidate)
                    self.add("contains", candidate, scalar(hit), "high-bit")
                for mask in range(8):
                    # Scan chooses the last order with every fixed slot leading.
                    n = mask.bit_count()
                    choice = max(
                        j
                        for j, perm in enumerate(ORDERS)
                        if all(mask & (1 << k) for k in perm[:n])
                    )
                    if idx != choice:
                        continue
                    if mask == 0 and t != self.sample[0]:
                        continue
                    pattern = [v if mask & (1 << i) else None for i, v in enumerate(t)]
                    fixed = key(t)[:n]
                    start = bisect_left(records, fixed + (0,) * (3 - n), key=key)
                    end = bisect_left(records, fixed + (MAX + 1,), key=key)
                    self.add("scan", pattern, proof(records[start:end]), f"mask-{mask}")
            del records

    def neighbors(self):
        for j, (s, p, o) in enumerate(self.sample):
            a, b, c = self.sample[(j + 1) % len(self.sample)]
            for kind, left, right in (
                ("forward", (0, s, p), (0, a, b)),
                ("reverse", (5, o, p), (5, c, b)),
                ("predicates", (1, s, o), (1, a, c)),
            ):
                postings = self.posts[left]
                self.add(kind, left[1:], proof((v,) for v in postings), "edge")
                partner = left if j % 4 == 0 else right
                joined = sorted(set(postings) & set(self.posts[partner]))
                label = kind + ("-self" if j % 4 == 0 else "-pair")
                self.add(
                    "intersect", [left, partner], proof((v,) for v in joined), label
                )
                self.add("intersect_count", [left, partner], scalar(len(joined)), label)

    def tail(self, s, p):
        i = bisect_left(self.rows, (s, p, 0))
        j = bisect_left(self.rows, (s, p, MAX + 1))
        return [o for _, _, o in self.rows[i:j]]

    def triangles(self):
        for s, p, _ in self.sample:
            first = self.tail(s, p)
            targets = set(first)
            results = [(x, y) for x in first for y in self.tail(x, p) if y in targets]
            self.add("join", [s, [p, p, p]], proof(results), "three-edge")
            self.add("aggregate", [s, [p, p, p]], scalar(len(results)), "three-edge")

    def generate(self, folder):
        self.ordered()
        self.neighbors()
        self.triangles()
        folder.mkdir()
        (folder / "queries.json").write_bytes(encoded(self.questions))
        (folder / "expected.json").write_bytes(encoded(self.answers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--draws", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    Reference(args.input, args.draws, args.seed).generate(args.output)
