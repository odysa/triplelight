"""Independent ordered answers from two passes over a SHA-pinned SPO file."""

from collections import defaultdict
from hashlib import sha256
from struct import Struct


SPO = Struct("<QQQ")
ONE = Struct("<Q")
PAIR = Struct("<QQ")
MAX = (1 << 64) - 1


def rows(path, expected):
    """Read the u64 stream as a set, preserving its original byte identity."""
    digest = sha256()
    previous = None
    with path.open("rb") as stream:
        while block := stream.read(8192 * SPO.size):
            if len(block) % SPO.size:
                raise ValueError("incomplete triple")
            digest.update(block)
            for row in SPO.iter_unpack(block):
                if previous is not None and previous > row:
                    raise ValueError("input is not in SPO order")
                if row != previous:
                    yield row
                previous = row
    if digest.hexdigest() != expected:
        raise ValueError("different coded rows SHA-256")


class Answer:
    """Trial wire digest of the actual rows, preserving order and multiplicities."""

    def __init__(self):
        self.digest = sha256()
        self.fold = self.count = 0

    def add(self, *row):
        self.digest.update((ONE if len(row) == 1 else PAIR).pack(*row))
        for value in row:
            self.fold = (((self.fold << 7) | (self.fold >> 57)) + value) & MAX
        self.count += 1

    def record(self, scalar=None):
        return dict(rows=self.count, fold=self.fold, sha256=self.digest.hexdigest(), scalar=scalar)

    def aggregate(self):
        total = Answer()
        total.add(self.count & MAX, self.count >> 64)
        return total.record(str(self.count))


def postings(source, requests):
    lists = {}
    for role, args, _ in requests:
        if role == "triangle":
            s, (p, _, r) = args
            for key in ((0, s, p), (0, s, r)):
                lists[key] = set()
        else:
            for order, a, b in args:
                lists[order, a, b] = set()
    size = 0
    for s, p, o in source:
        size += 1
        if (0, s, p) in lists:
            lists[0, s, p].add(o)
        if (1, s, o) in lists:
            lists[1, s, o].add(p)
        if (5, o, p) in lists:
            lists[5, o, p].add(s)
    return size, lists


def evaluate(path, digest, requests):
    """Use sets for the outside edges. The second scan emits x,y in order."""
    size, lists = postings(rows(path, digest), requests)
    active = defaultdict(list)
    results = []
    for role, args, found in requests:
        answer = Answer()
        if role == "triangle":
            s, (p, q, r) = args
            counts = dict(proper=0, endpoints=set())
            active[q].append((s, lists[0, s, p], lists[0, s, r], counts, answer))
        else:
            left, right = (lists[tuple(key)] for key in args)
            lo, hi = sorted((len(left), len(right)))
            counts = dict(shorter=lo, longer=hi)
            for value in sorted(left & right):
                answer.add(value)
        results.append((counts, answer))
    for x, q, y in rows(path, digest):
        for s, roots, targets, counts, answer in active.get(q, ()):
            if x in roots and y in targets:
                answer.add(x, y)
                counts["proper"] += int(s != x and x != y and s != y)
                counts["endpoints"].add(y)
    for counts, answer in results:
        if "endpoints" in counts:
            counts["endpoints"] = len(counts["endpoints"])
        counts["matches"] = answer.count
        if not answer.count or counts.get("proper") == 0:
            raise ValueError("selected query lost a witness")
    return size, results
