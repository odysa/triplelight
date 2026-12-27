"""Independent graph, POS decoder, physical admission oracle for a fixed COUNT / SELECT fixture."""
import hashlib
import struct
from dataclasses import dataclass
from itertools import groupby


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


# All lists use distinct cardinalities. This identifies POS runs without a dictionary,
# even if a different builder changes the predicate order.
LISTS = tuple(range(64*i, 64*i + 1024+i) for i in range(9)) + (
    range(1544, 2312), range(0, 1024, 2), range(0, 1539, 3), range(511),
    range(128, 192), range(128, 193), range(128, 160), range(128, 159))
ROWS = sum(map(len, LISTS))
NAMES = {len(ys): p for p, ys in enumerate(LISTS)}
require(len(NAMES) == len(LISTS), "ambiguous POS frequencies")
BLOCK = 256
BIG = (0, 1, 2)
KNOWN = ("cursor", "packed", "auto")


def graph():
    return "".join(f"<urn:s:{s:05d}> <urn:p:{p:02d}> <urn:o> .\n"
                   for p, subjects in enumerate(LISTS) for s in subjects).encode()


@dataclass(frozen=True)
class Case:
    name: str
    arms: tuple = BIG
    selector: str = "auto"
    tail: str = "full"           # 'off' means no backend switch at all
    log: bool = True
    storage: str = "disk"
    output: str = "count"
    cache: int = 128
    guard: str = ""

    @property
    def sparql(self):
        head = "(COUNT(*) AS ?n)" if self.output == "count" else "?s"
        patterns = " ".join(f"?s <urn:p:{p:02d}> <urn:o> ." for p in self.arms)
        return f"SELECT {head} WHERE {{ {patterns} }}"

    @property
    def keys(self):
        # Membership in the generated ranges is independent of any physical order.
        return [s for s in LISTS[self.arms[0]]
                if all(p < len(LISTS) and s in LISTS[p] for p in self.arms[1:])]

    @property
    def ordered(self):
        if max(self.arms) >= len(LISTS):
            return []
        return sorted(self.arms, key=lambda p: len(LISTS[p]))


CASES = [
    Case("default", selector="", tail="off", log=False),
    Case("inherit", selector=""),
    *(Case("invalid-" + s, selector=s) for s in ("adaptive", "calibrated", "cardinality")),
    Case("invalid-off", selector="private-control", tail="off"),
    Case("cursor", selector="cursor"), Case("cursor-lean", selector="cursor", log=False),
    Case("forced", selector="packed"), Case("forced-lean", selector="packed", log=False),
    Case("auto"), Case("auto-lean", log=False), Case("auto-off", tail="off"),
    Case("guard10", cache=10, guard="owners"), Case("guard11", cache=11),
    Case("wrong11", cache=11, guard="irrelevant"), Case("owners11", cache=11, guard="owners"),
    Case("guard12", cache=12),
    Case("decoded", selector="packed", tail="decoded"),
    Case("reordered", (2, 0, 1)), Case("disjoint", (9, 0, 1)),
    Case("fan8", tuple(range(8))), Case("fan9", tuple(range(9))),
    Case("fan9-lean", tuple(range(9)), log=False),
    Case("fan9-forced", tuple(range(9)), "packed"),
    Case("stride2", (10, 0, 1)), Case("stride3", (0, 11, 1)),
    Case("floor", (12, 0, 1), "packed"), Case("small", (13, 14, 12)),
    Case("small31", (16, 13, 10)), Case("small32", (15, 13, 10)),
    Case("short64", (13, 0), "packed"), Case("general65", (14, 0), "packed"),
    Case("missing", (0, 1, 99), "packed"),
    *(Case("memory-" + (s or "inherit"), selector=s, storage="memory")
      for s in ("", "cursor", "packed", "auto", "private-control")),
    Case("ids", (1, 0, 10), output="ids"), Case("ids-skip", (0, 1, 11), "cursor", output="ids"),
    Case("ids-refused", (0, 1, 11), "packed", "off", output="ids"),
    Case("ids-none", (0, 9, 1), output="ids"),
]
PLAIN = {"guard11", "owners11", "default", "forced-lean", "auto-lean", "floor", "short64", "missing",
         "invalid-adaptive", "auto-off", "ids", "ids-skip", "ids-refused", "ids-none"}


def crc(data):
    crc32 = 0xffffffff
    for b in data:
        crc32 ^= b
        for _ in range(8):
            crc32 = (crc32 >> 1) ^ (0x82f63b78 if crc32 & 1 else 0)
    return crc32 ^ 0xffffffff


def decode(data):
    """Check V5 CRC, footer and all three lanes. Reject any other codec or fixture."""
    require(data[:24] == struct.pack("<8sQQ", b"RDFIDX05", ROWS, BLOCK), "POS header/stride")
    blocks = (ROWS+BLOCK-1)//BLOCK
    at = len(data) - 32 - 36*blocks
    require(at >= 24 and hashlib.sha256(data[:24]+data[at:-32]).digest() == data[-32:],
            "POS directory seal")
    pos, lengths, rows, fences = 24, [], [], []
    for rank, (p, o, s, chk, size) in enumerate(struct.iter_unpack("<QQQIQ", data[at:-32])):
        require(27 <= size <= at-pos, "POS payload length")
        b = data[pos:pos+size]
        require(crc(b) == chk, "POS CRC")
        lengths.append(size)
        n = min(BLOCK, ROWS-BLOCK*rank)
        lanes, cursor = [], 27
        for i, base in enumerate(struct.unpack_from("<QQQ", b)):
            width = b[24+i]
            require(width <= 64 and base, "expected plain IRI lanes")
            end = cursor + (n*width+7)//8
            stream = int.from_bytes(b[cursor:end], "little")
            cursor = end
            limb = []
            for _ in range(n):
                delta = stream & ((1 << width)-1)
                stream >>= width
                if i == 0:
                    base += delta
                limb.append(base if i == 0 else base+delta)
            require(not stream and max(limb) < 1 << 64, "padding or overflow")
            lanes.append(limb)
        rows.extend(zip(*lanes))
        require(cursor == size and rows[-1] == (p, o, s), "POS fence/width")
        fences.append(p)
        pos += size
    require(pos == at and all(a < b for a, b in zip(rows, rows[1:])), "POS order")
    require(len({t[1] for t in rows}) == 1, "POS constant object")
    # Map actual subject IDs to incidence signatures. This checks the whole
    # decoded relation up to subject renaming. The CLI additionally checks IRIs.
    numeric, semantic, spans = {}, {}, {}
    offset = 0
    for term, it in groupby(rows, key=lambda r:r[0]):
        group = list(it)
        p = NAMES.get(len(group))
        require(p is not None and p not in spans, "POS predicate identity")
        a, b = offset, offset+len(group)
        lo = sum(f < term for f in fences)
        hi = sum(f <= term for f in fences)
        end = min(blocks, hi+1)
        lower = max(0, min(ROWS, BLOCK*hi) - BLOCK*(lo+1))
        spans[p] = (a, b, lo, end, lower)
        offset = b
        for _, _, s in group:
            numeric[s] = numeric.get(s, 0) | 1 << p
        for s in LISTS[p]:
            semantic[s] = semantic.get(s, 0) | 1 << p
        require((group[-1][2]//64 - group[0][2]//64 + 1) <= len(group)//2,
                "fixture too sparse for dense spans")
    require(len(spans) == len(LISTS) and sorted(numeric.values()) == sorted(semantic.values()),
            "POS incidence mismatch")
    return spans, lengths


def pools(c):
    """Four stored triple orders, dictionary has three shares, PSO gives a share to columns."""
    if c.storage != "disk" or c.tail == "off":
        return []
    group = 16*BLOCK*24
    return [n*group for divisor in (7,8,7,7)
            if (n := min(32*1024*1024//group, c.cache*1024*1024//divisor//group//16))]


def price(c, layout):
    """Compute directory prices, including the legacy first-eight quote for fan-in nine."""
    spans, sizes = layout
    k = len(c.arms)
    disk = c.storage == "disk"
    counts = [len(LISTS[p]) for p in c.ordered[:8]]
    m = min(counts)
    blocks = local = covered = projected = all_bytes = 0
    if disk:
        for i, p in enumerate(c.ordered):
            _, _, lo, end, lower = spans[p]
            amount = sum(sizes[lo:end])
            all_bytes += amount
            blocks += end-lo
            if i < 8:
                # Every admitted fixture arm visits all directory candidates.
                require(end-lo <= m, "partial cursor price unsupported")
                local += amount
                covered += min(ROWS, end*BLOCK) - lo*BLOCK
                projected += lower
    features = [[local, 24*covered, 0, m*(k-1), m, 0, 0],
                [local, 24*(covered-projected), 0, 2*k, sum(counts), 0, k]]
    scores = [sum(a*b for a,b in zip(f, (2,1,8192,192,8,64,8192))) for f in features]
    chosen, reason = c.selector.capitalize(), "Forced"
    if c.selector == "auto":
        chosen = "Cursor"
        if k > 8:
            reason = "Unsupported"
        elif not disk:
            reason = "MissingProfile"
        elif m < 32 or max(counts) < 512:
            reason = "Cardinality"
        else:
            reason = "Cost"
            if scores[1] < scores[0]:
                chosen = "Packed"
    elif c.selector not in KNOWN:
        chosen, reason = "inherited", None
    ready = len(pools(c)) == 4 or (len(pools(c)) == 3 and c.guard == "owners")
    accepted = (chosen != "Cursor" and ready and k <= 8 and m >= 512
                and max(counts) <= 16*m)
    outcome = "Accepted" if accepted else ("Planned" if chosen == "Cursor" else "Declined")
    return dict(schema="repr-1", shape="intersection", operator=chosen, reason=reason,
                outcome=outcome, inputs=[m,max(counts)], exact_inputs=True, rows=m, scratch=0,
                budget=None, arms=k, known=k if disk else 0, sampled=0, shared=0,
                packed=k if disk else 0, adaptive=0, blocks=blocks, local_bytes=all_bytes,
                references=0, features=features, scores=scores)


def expected(c, layout):
    ids, n, k = c.output == "ids", len(c.keys), len(c.arms)
    ordered = c.ordered
    strategy = ("project-star-center" if ids else "count-star") if ordered else (
               "empty" if ids else "count-empty")
    plan = (f"plan_trace strategy={strategy} patterns={k} in=1 out={n if ids else 1} us=@"
            + ("" if ids else f" count={n}"))
    if not ordered or (k == 2 and len(LISTS[ordered[0]]) <= 64):
        return plan, [], None, []
    d = price(c, layout)
    logged = c.log and c.selector in KNOWN
    selected = d["operator"]
    request = c.selector if c.selector in KNOWN else ("unrecognized" if c.selector else "unset")
    intent = f"request={request} selected={selected}"
    if d["reason"]:
        intent += " reason=" + d["reason"]
    if (logged or c.selector == "auto") and k <= 8 and d["known"] == k:
        x,y = d["scores"]
        intent += f" exact_inputs=true sampled=0 cursor_units={x} packed_units={y}"
    else:
        intent += " prices=none"
    status = {"Accepted": f"accepted matches={n} next=return",
              "Planned":"skipped next=caller", "Declined":"declined next=caller"}[d["outcome"]]
    physical = [f"physical intersection {intent} arms={k} output={c.output} reader={status}"]
    access = []
    if d["outcome"] != "Accepted":
        if not ids:
            physical.append(f"physical fallback operator=tail-count kernel=scan-seek matches={n}")
    else:
        spans, lengths = layout
        for p in ordered:
            a,b,_,_,_ = spans[p]
            start,end = a//BLOCK, (b+BLOCK-1)//BLOCK
            full = max(0, b//BLOCK-(a+BLOCK-1)//BLOCK) if c.tail == "full" else 0
            rows = min(ROWS, end*BLOCK) - start*BLOCK
            access.append((b-a, full,
                f"packed_access frames={end-start} payload_bytes={sum(lengths[start:end])} "
                f"matched_rows={b-a} frame_rows={rows} decoded_rows={rows-BLOCK*full} "
                f"mask_rows={BLOCK*full} lane_rows=0 gap_frames=0 shared_frames=0 references=0 "
                "donor_retries=0 donor_bytes=0 donor_rows=0 donor_decoded_rows=0"))
    return plan, physical, d if logged else None, access
