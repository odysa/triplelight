"""Independent counter model for distinct non-anchor discoveries."""

from dataclasses import dataclass
from functools import lru_cache

GUARD = (
    "vertices frontier scratch batches work lookups closure leading spoke counts probes "
    "initialization candidates relinks migrations"
).split()
LEDGER = "peak admitted materialized refusals refused reserved spill live cleanup".split()
COLUMNS = ["ticket", "policy", "delivery", "arm", "status", "decision"] + GUARD + LEDGER
ARMS = ("off", "count", "linear-count", "align", "linear-align", "batch", "linear-batch")
DELIVERIES = ("ids", "owned")
MASK = (1 << 64) - 1
TAG = 1 << 60


def mixed(index):
    return ((TAG + index) * 0x9E3779B97F4A7C15) & MASK


@lru_cache(maxsize=65536)
def reverse(index):
    return int(f"{mixed(index):064b}"[::-1], 2)


@lru_cache(maxsize=None)
def clustered(n, end):
    width = 1 << (n - 1).bit_length()
    residue = width - 1 if end else 0
    shifts = 64 - (width.bit_length() - 1)
    prior = int(f"{residue:064b}"[::-1], 2) >> shifts
    ids = []
    for i in range(4 * n * width):
        if mixed(i) >> shifts == prior:
            ids.append(i)
            if len(ids) == n:
                return tuple(ids)
    raise ValueError("insufficient cluster candidates")


def fixtures():
    for layout in ("chain", "fan"):
        for depth in (16, 17, 4096, 4097):
            for hit in (False, True):
                yield Case(layout, depth - 1, hit)
    for layout in ("low", "high"):
        for n in (64, 256, 384):
            for hit in (False, True):
                yield Case(layout, n, hit)


@dataclass(frozen=True)
class Case:
    layout: str
    n: int
    hit: bool

    def ids(self):
        if self.layout in ("low", "high"):
            return clustered(self.n, self.layout == "high")
        return range(2, self.n + 2)

    def settings(self):
        cap = (self.n + 1, 1 << 22)
        yield "normal", 32 << 20, 4096, 65536
        yield "tiny", 32 << 20, 16, 64
        yield "expanded", 32 << 20, *cap
        for label, width in (("links", 16), ("tiers", 24)):
            for lanes in (0, 128):
                peak = self.n * width + lanes
                name = label + ("-batch" if lanes else "")
                yield name + "-short", peak - 1, *cap
                yield name + "-exact", peak, *cap


class Stop(Exception):
    pass


class Walk:
    def __init__(self, case, arm, quota, limit, work):
        self.case = case
        self.keys = case.ids()
        self.quota = quota
        self.limit = limit - 1
        self.ceiling = work
        self.count = arm.endswith("count")
        self.linear = arm.startswith("linear-")
        self.batch = arm.endswith("batch")
        self.n = 0
        self.capacity = 0
        self.tiers = []
        self.buckets = []
        self.r = dict.fromkeys(GUARD, 0)

    def step(self, kind, n=1):
        amount = min(n, self.ceiling - self.r["work"])
        self.r["work"] += amount
        self.r[kind] += amount
        if kind in ("candidates", "relinks"):
            self.r["probes"] += amount
        if amount != n:
            raise Stop("WorkLimit")

    def allocate(self, width):
        if self.capacity == self.limit:
            raise Stop("VertexLimit")
        room = self.quota - self.r["scratch"] - self.r["frontier"]
        size = min(room // width, self.capacity or 8, self.limit - self.capacity)
        if not size:
            raise Stop("Workspace")
        self.r["frontier"] += size * width
        self.capacity += size
        return size

    def tier(self, index):
        # All arrivals are distinct and the anchor is held separately.
        code = mixed(index)
        for size, used in self.tiers:
            slot = (code * (size * 2)) >> 64
            count = 1
            while slot in used:
                slot = (slot + 1) % (2 * size)
                count += 1
            self.step("probes", count)
            if len(used) < size:
                used.add(slot)
                return
        size = self.allocate(24)
        self.step("initialization", (2 * size + 63) // 64)
        self.step("probes")
        self.tiers.append((size, {(code * (size * 2)) >> 64}))

    def links(self, index):
        # Split the oldest unexpanded bucket before linking a new key.
        # Store each chain in reverse order for exact partial cutoffs.
        h = reverse(index)
        n = self.n
        if n:
            stride = 1 << (n.bit_length() - 1)
            b = h % stride
            if b < n - stride:
                b = h % (2 * stride)
            self.step("probes")
            self.step("candidates", len(self.buckets[b]))
        if n == self.capacity:
            self.allocate(16)
        self.step("probes")
        self.buckets.append([])
        if n:
            self.step("probes")
            old = n - stride
            items = self.buckets[old]
            self.buckets[old] = []
            for earlier in reversed(items):
                self.step("relinks")
                target = earlier % (2 * stride)
                self.r["migrations"] += int(target == n)
                self.buckets[target].append(earlier)
            b = h % stride
            if b <= old:
                b = h % (2 * stride)
        else:
            b = 0
        self.buckets[b].append(h)

    def arrive(self):
        self.step("closure")
        index = self.keys[self.n]
        if self.linear:
            self.links(index)
        else:
            self.tier(index)
        self.n += 1
        self.r["vertices"] += 1

    def expand(self, i):
        anchor_last = self.case.layout in ("low", "high")
        if i == 0:
            if not anchor_last:
                self.step("closure")
            arrivals = 1 if self.case.layout == "chain" else self.case.n
            for _ in range(arrivals):
                self.arrive()
            if anchor_last:
                self.step("closure")
        elif i == self.case.n:
            self.step("closure")
        elif self.case.layout == "chain":
            self.arrive()
        self.step("closure")

    def prove(self):
        self.step("lookups", 8)
        self.r["vertices"] = 1
        if self.batch:
            self.r["scratch"] = 128
        first = 0
        while first <= self.n:
            stop = min(first + (8 if self.batch else 1), self.n + 1)
            self.r["batches"] += int(self.batch)
            self.step("leading", stop - first)
            if stop == self.case.n + 1:
                fixed = "counts" if self.count else "spoke"
                self.step(fixed)
                if self.case.hit:
                    self.step(fixed)
                    self.step("counts")
                    return "Witness"
                self.step("leading")
            for vertex in range(first, stop):
                self.expand(vertex)
            first = stop
        return "Empty"


def prediction(case, arm, quota, vertices, work):
    w = Walk(case, arm, quota, vertices, work)
    try:
        outcome = "None" if arm == "off" else w.prove()
    except Stop as cutoff:
        outcome = str(cutoff)
    return dict(decision=outcome, **w.r)
