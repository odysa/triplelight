"""Independent triangle and projected bag checks over actual LE triples."""

from array import array
from bisect import bisect_left
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import pairwise
from struct import Struct


ROW = Struct("<QQQ")
KEY = Struct("<QQ")
LIMIT = 5_000_000
KEY_LIMIT = 131_072
SMALL = 4_096
NAMES = "PQR"


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def region():
    return defaultdict(lambda: array("Q"))


def read(path, predicates):
    check(len(set(predicates)) == len(predicates) == 3 and
          all(type(k) is int and 0 <= k < 2**64 for k in predicates), "three distinct u64 predicates")
    check(path.is_file() and path.stat().st_size <= LIMIT*ROW.size, "input bound")
    graph = {p: (region(), region()) for p in predicates}
    digest = sha256()
    prev = None
    total = 0
    with path.open("rb") as stream:
        while raw := stream.read(8192*ROW.size):
            digest.update(raw)
            check(len(raw) % ROW.size == 0, "partial u64 triple")
            for item in ROW.iter_unpack(raw):
                check(prev is None or prev < item, "triples must be sorted and unique")
                prev = item
                s, p, o = item
                check(p in graph, "unregistered predicate")
                fwd, rev = graph[p]
                fwd[s].append(o)
                rev[o].append(s)
                total += 1
                check(total <= LIMIT and len(fwd) <= KEY_LIMIT and len(rev) <= KEY_LIMIT,
                      "relation key or triple bound")
    # S is the primary sort key. Each outgoing and incoming list is sorted.
    return tuple(graph[p] for p in predicates), {"sha256": digest.hexdigest(),
            "triples": total, "bytes": total*ROW.size}


def histogram(freq):
    rows = sum(k*v for k, v in freq.items())
    keys = sum(freq.values())
    return {"rows": rows, "distinct": keys, "excess": rows-keys,
            "peak": max(freq, default=0), "hist": [list(t) for t in sorted(freq.items())]}


def shape(mapping):
    # Exact equality within one predicate and direction. These payload counts
    # use no index encoding, run metadata or candidate heuristics.
    freq = Counter()
    labelled = sha256()
    copies = Counter()
    runs = len(mapping)
    for a in sorted(mapping):
        adjacent = mapping[a]
        freq[len(adjacent)] += 1
        runs += sum(v-u != 1 for u, v in pairwise(adjacent))
        labelled.update(KEY.pack(a, len(adjacent)))
        copies[adjacent.tobytes()] += 1
    return dict(histogram(freq), degree_sha256=labelled.hexdigest(), unit_runs=runs,
                list_classes=len(copies), unique_payload=sum(map(len, copies))//array("Q").itemsize,
                peak_reuse=max(copies.values(), default=0))


class Projection:
    """Digest in numeric (left, right) order, with exact witness multiplicity."""

    def __init__(self):
        self.freq = Counter()
        self.buffer = bytearray()
        self.digest = sha256()

    def add(self, a, c, n):
        self.freq[n] += 1
        self.buffer.extend(ROW.pack(a, c, n))
        if len(self.buffer) >= 65536:
            self.digest.update(self.buffer)
            self.buffer.clear()

    def result(self):
        final = self.digest.copy()
        final.update(self.buffer)
        return dict(histogram(self.freq), endpoint_sha256=final.hexdigest())


def composer(ab, bc, cb, wedges, force):
    """Return a row-wise product. Never represent all wedges or a full join."""
    pairs = len(ab)*len(cb)
    width = (len(bc)+7)//8
    dense_ok = ((2*width+160)*len(cb) <= 64*1024**2 and
                pairs <= 16_000_000 and pairs*max(1, (width+7)//8) <= 512_000_000)
    use_masks = force == "bits" or (force is None and dense_ok and pairs <= wedges)
    if not use_masks:
        check(force in (None, "expand") and wedges <= 40_000_000, "expansion work bound")

        def expand(keys):
            counts = Counter()
            for key in keys:
                counts.update(bc.get(key, ()))
            return sorted(counts.items())

        return "expand", expand
    check(dense_ok, "bit matrix bound")
    position = {v: i for i, v in enumerate(bc)}

    def mask(keys):
        data = bytearray(width)
        for key in keys:
            i = position.get(key)
            if i is not None:
                data[i//8] |= 1 << (i % 8)
        return int.from_bytes(data, "little")

    incoming = [(z, mask(cb[z])) for z in sorted(cb)]

    def intersect(keys):
        u = mask(keys)
        if u:
            for z, v in incoming:
                count = (u & v).bit_count()
                if count:
                    yield z, count

    return "bits", intersect


def enumerate_small(ab, cb, cells):
    if cells is None:
        return None
    triples = []
    for x, z, expected in cells:
        short, long = sorted((ab[x], cb[z]), key=len)
        before = len(triples)
        for y in short:
            j = bisect_left(long, y)
            if j != len(long) and long[j] == y:
                triples.append((x, y, z))
        check(len(triples)-before == expected, "small bag disagrees with product")
    return b"".join(ROW.pack(*row) for row in sorted(triples))


def star(ab, ba, bc, cb, ac, mid, first, projections):
    """Exactly one shared middle. The unfiltered endpoint bag is its cross product."""
    starts, ends = ba[mid], bc[mid]
    digest = sha256(KEY.pack(len(starts), len(ends)))
    for values in (starts, ends):
        for v in values:
            digest.update(v.to_bytes(8, "little"))
    cardinality = len(starts)*len(ends)
    pre = dict(histogram({1: cardinality}), endpoint_sha256=None,
               product_sha256=digest.hexdigest())
    targets = set(ends)
    post = Projection()
    per_start = Counter()
    cells = [] if first else None
    for x in starts:
        degree = 0
        for z in ac.get(x, ()):
            if z in targets:
                post.add(x, z, 1)
                degree += 1
                if cells is not None:
                    if len(cells) == SMALL:
                        cells = None
                    else:
                        cells.append((x, z, 1))
        if degree:
            per_start[degree] += 1
    return {"kernel": "one-hub", **projections,
            "before": pre, "after": post.result(), "left_after": histogram(per_start),
            "left_before": histogram({len(ends): len(starts)})}, enumerate_small(ab, cb, cells)


def turn(left, right, closure, first, force):
    ab, ba = left
    bc, cb = right
    _, ac = closure
    hubs, edges_ab, edges_bc = Counter(), Counter(), Counter()
    for m in ba.keys() & bc.keys():
        p, q = len(ba[m]), len(bc[m])
        hubs[p*q] += 1
        edges_ab[q] += p
        edges_bc[p] += q
    targets = Counter(sum(len(ba.get(m, ())) for m in mids) for mids in cb.values())
    targets.pop(0, None)
    projections = {"hubs": histogram(hubs), "right_before": histogram(targets),
                   "left_edge_before": histogram(edges_ab), "right_edge_before": histogram(edges_bc)}
    wedges = projections["hubs"]["rows"]
    check(all(v["rows"] == wedges for v in projections.values()), "degree projections")
    if force is None and wedges >= 1024 and sum(hubs.values()) == 1:
        mid = next(m for m in ba if m in bc)
        return star(ab, ba, bc, cb, ac, mid, first, projections)
    kind, product = composer(ab, bc, cb, wedges, force)
    before, after = Projection(), Projection()
    left_before, left_after = Counter(), Counter()
    cells = [] if first else None
    emitted = 0
    for x, mids in ab.items():
        allowed = set(ac.get(x, ()))
        lpre = lpost = 0
        for z, count in product(mids):
            before.add(x, z, count)
            lpre += count
            if z in allowed:
                after.add(x, z, count)
                lpost += count
                emitted += count
                if emitted > SMALL:
                    cells = None
                if cells is not None:
                    cells.append((x, z, count))
        if lpre:
            left_before[lpre] += 1
        if lpost:
            left_after[lpost] += 1
    pre, post = before.result(), after.result()
    check(wedges == pre["rows"] and emitted == post["rows"], "degree or closure total")
    return {"kernel": kind, **projections, "before": pre, "after": post,
            "left_before": histogram(left_before), "left_after": histogram(left_after)}, \
        enumerate_small(ab, cb, cells)


def oracle(path, predicates, force=None):
    g, raw = read(path, predicates)
    rel = {name: {"out": shape(fwd), "in": shape(rev)}
           for name, (fwd, rev) in zip(NAMES, g, strict=True)}
    check(sum(v["out"]["rows"] for v in rel.values()) == raw["triples"], "input count")
    joins = {}
    for i, name in enumerate(("PQ", "QR", "RP")):
        joins[name], sample = turn(g[i], g[(i+1) % 3], g[(i+2) % 3], i == 0, force)
        if i == 0:
            bag = sample
    totals = {item["after"]["rows"] for item in joins.values()}
    check(len(totals) == 1, "rotated counts disagree")
    count = totals.pop()
    check((bag is None and count > SMALL) or (bag is not None and len(bag) == count*ROW.size),
          "small bag coverage")
    return {"schema": "rect-cycle-v1", "predicates": list(predicates), "input": raw,
            "degrees": rel, "joins": joins, "count": count, "distinct_xyz": count,
            "bag_sha256": None if bag is None else sha256(bag).hexdigest()}, bag
