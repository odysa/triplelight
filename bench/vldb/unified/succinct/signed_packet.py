"""Strict SPO source and an independent stable PSO transposition for the signed panel."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import struct

from evidence import RESULTS, require
from transport_panel import DUMP

N = 10_000_000
SCOPES = (
    (0, None, N),
    (2, None, N),
    (2, 500_001, 4_000_000),
    (2, 500_008, 260_000),
    (2, 500_099, 10_000),
    (2, 0, 0),
)
LIMITS = (1, 31, 1024, 16_384)
ROW = struct.Struct("<QQQ")
TOP = (1 << 64) - 1


def specs(scopes=SCOPES):
    """Slot 10*i denotes exhaustion. Other slots are strict early stops."""
    for i, (order, fixed, n) in enumerate(scopes):
        for j, k in enumerate((*LIMITS, None), start=1):
            if k is not None and k >= n:
                continue
            slot = 10*i + (0 if k is None else j)
            spec = f"{slot}:{order}"
            if fixed is not None:
                spec += f":{fixed}"
            if k is not None:
                spec += f"/{k}"
            yield dict(slot=slot, order=order, fixed=fixed, limit=k, scope=n,
                       spec=spec, rows=n if k is None else k)


class Ordered:
    def __init__(self):
        self.fold = self.rows = 0
        self.hash = sha256()
        self.previous = None
        self.counts = Counter()
        self.pages = {}

    def push(self, s, p, o, raw):
        if self.previous != (s, p):
            self.counts[p] += 1
            self.previous = s, p
        for value in (s,p,o):
            self.fold = (((self.fold << 7) | (self.fold >> 57)) + value) & TOP
        self.rows += 1
        self.hash.update(raw)
        if self.rows in LIMITS:
            self.pages[self.rows] = self.snapshot()

    def snapshot(self):
        return dict(sha256=self.hash.hexdigest(), fold=self.fold, groups=sum(self.counts.values()),
                    predicates=len(self.counts), repeated=sum(v > 1 for v in self.counts.values()))


def canonical(stream):
    while chunk := stream.read(ROW.size * 65_536):
        require(len(chunk) % ROW.size == 0, "partial SPO record")
        yield from ROW.iter_unpack(chunk)


def transpose(rows, scopes=SCOPES):
    """Preserve SPO stability within each predicate. Each bucket stores 24 B per row."""
    buckets = defaultdict(bytearray)
    monitors = {(order, fixed): Ordered() for order, fixed, _ in scopes}
    spo = monitors[0, None]
    previous = None
    for row in rows:
        require(previous is None or previous < row, ("canonical order", previous, row))
        previous = row
        s, p, o = row
        raw = ROW.pack(s, p, o)
        buckets[p].extend(raw)
        spo.push(s, p, o, raw)
    pso = monitors[2, None]
    for p in sorted(buckets):
        fixed = monitors.get((2, p))
        for s, actual, o in ROW.iter_unpack(buckets.pop(p)):
            require(actual == p, "bucket membership")
            raw = ROW.pack(s, p, o)
            pso.push(s, p, o, raw)
            if fixed:
                fixed.push(s, p, o, raw)
    packet = []
    for case in specs(scopes):
        observed = monitors[case["order"], case["fixed"]]
        require(observed.rows == case["scope"], (case, observed.rows))
        values = observed.snapshot() if case["limit"] is None else observed.pages[case["limit"]]
        packet.append(case | values)
    return packet


def check(packet):
    expected = list(specs())
    by_slot = {}
    for ref, case in zip(expected, packet, strict=True):
        require(all(case[key] == value for key, value in ref.items()), case)
        n, g, p, r = (case[key] for key in ("rows", "groups", "predicates", "repeated"))
        require(0 <= r <= p and p+r <= g <= n and p <= 128, case)
        require((p > 0) == (n > 0) and 0 <= case["fold"] <= TOP, case)
        require(len(bytes.fromhex(case["sha256"])) == 32, case)
        if case["fixed"] is not None:
            require(p == int(n > 0), case)
        by_slot[case["slot"]] = case
    require(by_slot[0]["sha256"] == DUMP, "wrong 10M SPO input")
    for slot in (0, 10):
        case = by_slot[slot]
        require((case["groups"], case["predicates"]) == (4_000_000, 128), case)
    with (RESULTS/"transport-a28.jsonl").open() as fp:
        prior = json.loads(next(fp))["cases"]
    with (RESULTS/"moved-a51"/"split.jsonl").open() as fp:
        page = json.loads(next(fp))["extra"]
    for slot, before in [(0, prior["0"][1]), (10, prior["189"][1]), (4, page)]:
        require(all(by_slot[slot][k] == before[k] for k in ("sha256","fold","rows")), slot)
    # Every PSO prefix through 16,384 belongs to the same leading predicate.
    for j in range(1, 5):
        require(all(by_slot[10+j][key] == by_slot[20+j][key] for key in
                    ("sha256","fold","rows","groups","predicates","repeated")), j)
    require(by_slot[50]["sha256"] == sha256().hexdigest() and not by_slot[50]["fold"], "miss")
    return by_slot


def oracle(path):
    with path.open("rb") as fp:
        packet = transpose(canonical(fp))
    check(packet)
    return packet
