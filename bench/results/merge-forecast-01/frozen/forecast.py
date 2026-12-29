"""BI11 PSO forecast for the registered two-request policy factorial. No engine inputs."""
from collections import Counter, deque
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import argparse
import json

ROOT = Path(__file__).resolve().parent
PLACEMENT = "e7d2a40849e63cd248c7aa39ed0b85bd21fc086270ceb69db2b23677c506b6ca"
ARMS = ("OO", "OF", "FF", "FO")
CAPS = (128, 256, 384)
METRICS = ("pso_hits", "pso_misses", "pso_reads", "pso_evictions")
PANEL = {"active": "477", "bypass": "377", "prewarm": "7477", "fresh": "77"}
LABEL = {"4": "types4", "3": "types3", "7": "feature7"}
ROLES = ("warm", "prior", "target", "repeat")
SIZE, BLOCK, BATCH, CHUNK = 880000, 256, 4096, 8192
TYPE = 2 * 17600000
COUNTRY = TYPE + SIZE + 80
PRODUCER = COUNTRY + 121000 + 2 * 8800000
END = PRODUCER + SIZE


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def descendants(start, end, n):
    """Count positive decimal strings with a prefix in [start,end), including itself."""
    count = 0
    while start < n:
        count += min(end, n) - start
        start *= 10
        end *= 10
    return count


def rank(x, n=SIZE):
    if not x:
        return 0
    total, prefix = 1, 0  # token 0, then nonzero siblings
    for digit in str(x):
        start = max(1, 10 * prefix)
        prefix = 10 * prefix + int(digit)
        total += descendants(start, prefix, n)
    # The terminal '>' follows every digit. All extensions of x sort earlier.
    return total + descendants(10*x, 10*x+10, n)


def products(label):
    if label == "7":
        residues = [p for p in range(40) if 7 in (p, (7*p+3) % 40, (13*p+11) % 40)]
        check(residues == [7, 12], "feature congruences")
        return (base + d for base in range(0, SIZE, 40) for d in residues)
    limit = 4 if label == "4" else 3
    return (base + d for base in range(0, SIZE, 20000) if (base // 20000) % 4 < limit
            for d in range(1000))


def bounds(start, end):
    """Range directory loads the block of the first row and, when distinct, the successor."""
    yield start // BLOCK
    if end // BLOCK != start // BLOCK:
        yield end // BLOCK


def batches(start, hi, end):
    """Through the batch containing the first row above inclusive hi, clipped to end."""
    while start < end and start <= hi + 1:
        stop = min(end, start + BATCH)
        yield from range(start // BLOCK, (stop - 1) // BLOCK + 1)
        start = stop


def cursor(rows):
    # A one-row prefix touches a second frame if it ends exactly at a fence.
    # Adjacent repeat visits do not move the memo, change the ref bit or count.
    def visits():
        for i in range(0, len(rows), 1024):
            for row, _ in groupby(rows[i:i+1024]):
                yield from bounds(row, row + 1)
    for block, _ in groupby(visits()):
        yield block


def merge(rows, placement):
    ordinary, fenced, parts = [], [], []
    for k in range(0, len(rows), CHUNK):
        part = rows[k:k+CHUNK]
        lo, hi = part[0], part[-1]
        first, last = lo // BLOCK, (hi + 1) // BLOCK
        selected = sorted(set(cursor(part)))
        width = last - first + 1
        data = dict(first=first, last=last, considered=width, selected=len(selected),
                    hits=sum((x + 1) % BLOCK == 0 for x in part), rows=len(part),
                    accepted=4 <= width <= 4096 and 2 * len(selected) <= width)
        if placement is not None:
            expected = placement[len(parts)]
            check(data == {key: expected[key] for key in data}, "placement")
        # scan_from first resolves the position and then the full predicate.
        full = [*bounds(lo, lo+1), *bounds(PRODUCER, END), *batches(lo, hi, END)]
        ordinary.extend(full)
        fenced.extend(selected if data["accepted"] else full)
        parts.append(data)
    check(placement is None or len(placement) == len(parts), "extra window")
    return ordinary, fenced, parts


def describe(stream):
    unique = set(stream)
    loads = Counter(x % 16 for x in unique)
    return dict(visits=len(stream), distinct=len(unique),
                min_shard=min(loads[i] for i in range(16)), max_shard=max(loads.values()),
                sha256=sha256("".join(f"{x}\n" for x in stream).encode()).hexdigest())


def construct(placement=None):
    """PSO requests in logical order. Caller and Rayon worker have separate memos."""
    maker_rank = {p: i for i, p in enumerate(sorted(range(11000), key=lambda p: str(p)+">"))}
    seed = [*bounds(TYPE, COUNTRY), *batches(TYPE, COUNTRY-1, COUNTRY)]
    streams, geometry = {}, {}
    for label, name in LABEL.items():
        keys = sorted((PRODUCER + rank(p), p) for p in products(label))
        rows = [i for i, _ in keys]
        makers = [COUNTRY + maker_rank[(7*p + 1) % 11000] for _, p in keys]
        n = len(rows)
        check(n == len(set(rows)) == (33000 if label == "3" else 44000), "unique products")
        desc = sum(b < a for a, b in zip(makers, makers[1:]))
        should_sort = n >= 16384 and desc > n // 64
        check(should_sort == (label != "4"), "country probe route")
        check(121000 > n*2 and desc > 0, "country hash and merge rejected")
        parts = []
        if SIZE <= 20 * n:
            registered = placement[name]["morsels"] if placement else None
            ordinary, fenced, parts = merge(rows, registered)
        else:
            ordinary = fenced = list(cursor(rows))
        check((ordinary != fenced) == (label == "4"), "effective policy")
        country = list(cursor(sorted(makers) if should_sort else makers))
        geom = dict(products=n, maker_count=len(set(makers)), descents=desc,
                    threshold=n//64, sorted_country=should_sort, windows=parts,
                    country=describe(country))
        for policy, stream in (("O", ordinary), ("F", fenced)):
            # Caller seed and planning endpoints, then worker scan, then country.
            # None denotes a POS scan of enough distinct frames to flush the caller memo.
            trace = [(0, seed if label != "7" else None), (0, list(bounds(PRODUCER, END))),
                     (1, stream), (0, list(bounds(COUNTRY, COUNTRY+121000))), (1, country)]
            streams[label, policy] = trace
            footprint = [b for _, seq in trace if seq for b in seq]
            geom[policy] = dict(producer=describe(stream), pso=describe(footprint))
        geometry[name] = geom
    return streams, geometry


def capacity(mib):
    # Three dictionary shares, four orders, PSO divisor +1 for functional columns.
    return max(1, (mib << 20) // 8 // (16*BLOCK*24))


class Clock:
    def __init__(self, slots):
        self.cap = slots
        self.flags = {}
        self.hands = [deque() for _ in range(16)]
        self.hits = self.misses = self.evictions = 0

    def visit(self, block):
        if block in self.flags:
            self.hits += 1
        else:
            self.misses += 1
            hand = self.hands[block % 16]
            if len(hand) == self.cap:
                while self.flags[hand[0]]:
                    self.flags[hand[0]] = False
                    hand.rotate(-1)
                del self.flags[hand.popleft()]
                self.evictions += 1
            hand.append(block)
        self.flags[block] = True

    def snapshot(self):
        return self.hits, self.misses, self.misses, self.evictions


def memo_hit(entries, block):
    if block in entries:
        pos = entries.index(block)
        entries[0], entries[pos] = entries[pos], entries[0]
        return True
    entries.insert(0, block)
    del entries[8:]
    return False


def classify(accesses, start, misses, occupancy):
    """Partition misses on the target and repeat by membership at request entry."""
    initial = set(accesses) & start
    absent = set(accesses) - initial
    lost = set(misses) & initial
    reloads = len(misses) - len(set(misses))
    check(absent <= set(misses), "hit on never-loaded block")
    check(len(misses) == len(absent) + len(lost) + reloads, "partition")
    # "Resident missed" counts resident keys missing at least once, even
    # if they saw a hit before eviction. Reloads are second or later misses.
    producer = sum(PRODUCER // BLOCK <= b <= (END-1) // BLOCK for b in lost)
    country = sum(COUNTRY // BLOCK <= b <= (COUNTRY+121000) // BLOCK for b in lost)
    check(producer + country == len(lost), "unexpected target key")
    return (len(accesses), len(set(accesses)), len(initial), len(absent), len(lost),
            producer, country, reloads, len(misses), len(start), occupancy)


HANDOFF = ("accesses", "distinct", "resident", "absent", "resident_missed",
           "lost_producer", "lost_country", "reloads", "misses", "occupancy_before", "occupancy_after")


def run(mib, seq, arm, streams, variant, handoff):
    cache = Clock(capacity(mib))
    memo = [[], []]
    result = {}
    for role, label in zip(ROLES[-len(seq):], seq, strict=True):
        policy = "O" if role == "warm" else arm[0 if role == "prior" else 1]
        before = cache.snapshot()
        collect = handoff is not None and role in ("target", "repeat")
        if collect:
            start = set(cache.flags)
            accesses, misses = [], []
        for step, (thread, events) in enumerate(streams[label, policy]):
            entries = memo[0 if variant == "single_tls" else thread]
            if events is None or (variant == "skip_type" and step == 0):
                entries.clear()
                continue
            if variant == "spo_pressure" and step in (1, 3):
                # Up to two distinct non-PSO frames for the planner's
                # greedy bound subject/predicate estimate on the caller.
                memo_hit(entries, -step)
                memo_hit(entries, -step-1)
            for b in events:
                if not memo_hit(entries, b):
                    if collect:
                        accesses.append(b)
                        if b not in cache.flags:
                            misses.append(b)
                    cache.visit(b)
        if collect:
            handoff.append((role, arm, *classify(accesses, start, misses, len(cache.flags))))
        result[role] = tuple(a-b for a, b in zip(cache.snapshot(), before, strict=True))
        check(len(cache.flags) == cache.misses-cache.evictions, "conservation")
    if "prior" in result:
        result["prior_target"] = tuple(map(sum, zip(result["prior"], result["target"], strict=True)))
    return result


def contrasts(values):
    oo, of, ff, fo = values
    return (fo-oo, ff-of, of-oo, ff-fo, (ff-of)-(fo-oo), ff-oo)


KEYS = ("cache_mb", "panel", "role", "metric")
FIELDS = ARMS + ("prior_if_off", "prior_if_fence", "current_after_off",
                 "current_after_fence", "interaction", "diagonal")


def predict(streams, variant="primary", handoff=None):
    rows = {}
    for mib in CAPS:
        for panel, seq in PANEL.items():
            parts = [] if handoff is not None else None
            turns = [run(mib, seq, arm, streams, variant, parts) for arm in ARMS]
            if handoff is not None:
                handoff.extend((mib, panel, *part) for part in parts)
            for role in turns[0]:
                for i, metric in enumerate(METRICS):
                    values = tuple(turn[role][i] for turn in turns)
                    check(values[0] == values[1] and values[2] == values[3], "current policy")
                    if panel in ("bypass", "fresh"):
                        check(len(set(values)) == 1, "sham treatment")
                    rows[mib, panel, role, metric] = values + contrasts(values)
    check(len(rows) == 180, "coverage")
    return rows


def table(header, rows):
    return "".join("\t".join(map(str, row))+"\n" for row in (header, *rows)).encode()


def render(placement=None):
    streams, geom = construct(placement)
    handoff = []
    rows = predict(streams, handoff=handoff)
    stress = []
    for variant in ("single_tls", "spo_pressure", "skip_type"):
        for key, values in predict(streams, variant).items():
            delta = tuple(v-r for v, r in zip(values, rows[key], strict=True))
            if any(delta):
                stress.append((variant, *key, *delta))
    return {"geometry.json": (json.dumps(geom, sort_keys=True, indent=2)+"\n").encode(),
            "predictions.tsv": table(KEYS+FIELDS, ((*k, *v) for k, v in rows.items())),
            "handoff.tsv": table(KEYS[:3]+("arm",)+HANDOFF, handoff),
            "stress.tsv": table(("scenario",)+KEYS+FIELDS, stress)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit", type=Path, help="write into a fresh, pre-created directory")
    parser.add_argument("--placement", type=Path, help="optional registration geometry check")
    args = parser.parse_args()
    placement = None
    if args.placement:
        raw = args.placement.read_bytes()
        check(sha256(raw).hexdigest() == PLACEMENT, "registration digest")
        placement = json.loads(raw)
    for name, raw in render(placement).items():
        if args.emit:
            with (args.emit / name).open("xb") as f:
                f.write(raw)
        else:
            check((ROOT / name).read_bytes() == raw, "different " + name)
    print("180 predicted cells, both diagnostic sweeps. No engine observations.")
