"""Held-out Feature3 forecast for the 471 diagnostic design. No observation reader."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent
CAPS = (162, 163, 164)
ARMS = ("OO", "FO")
PHASES = ("before", "after")
METRICS = ("pso_hits", "pso_misses", "pso_reads", "pso_evictions")
SINGLES = ("prior", "target", "repeat")
HEADER = ("phase", "cache_mb", "panel", "role", "metric", "OO", "FO", "FO_minus_OO")
PRODUCTS = 80_000 * 11
MAKERS = 1_000 * 11
COUNTRIES = MAKERS + 10_000 * 11
TYPE = 2 * (20 * PRODUCTS)
COUNTRY = TYPE + PRODUCTS + 80
COUNTRY_END = COUNTRY + COUNTRIES
PRODUCER = COUNTRY_END + 2 * (10 * PRODUCTS)
PRODUCER_END = PRODUCER + PRODUCTS
BLOCK, BATCH, MERGE, CURSOR = 256, 4096, 8192, 1024
SHARDS, MEMO = 16, 8
CALLER, WORKER = 0, 1


def ordinal(x, n):
    """Count preceding decimal IRI tails independently within each candidate length."""
    if not 0 <= x < n:
        raise ValueError("outside dictionary")
    width = len(str(x))
    earlier = 0
    for size in range(1, len(str(n - 1)) + 1):
        lo = 0 if size == 1 else 10 ** (size - 1)
        hi = min(n, 10 ** size)
        if size <= width:
            # Equal prefixes end with '>' and come AFTER any extension.
            stop = x // (10 ** (width - size))
        else:
            # A longer string beginning with x sorts before x itself.
            stop = (x + 1) * 10 ** (size - width)
        earlier += max(0, min(stop, hi) - lo)
    return earlier


def residues(feature):
    return [r for r in range(40) if feature in {r, (7*r + 3) % 40, (13*r + 11) % 40}]


def bounds(lo, end):
    """A half-open, nonempty prefix interval with a successor in the index."""
    first, last = lo // BLOCK, end // BLOCK
    return [first] if first == last else [first, last]


def scan(lo, end):
    """Blocks read by successive materialized 4096-row batches."""
    return [block for pos in range(lo, end, BATCH)
            for block in range(pos // BLOCK, (min(pos + BATCH, end) - 1) // BLOCK + 1)]


def positioned(part):
    lo = part[0]
    # The first row beyond hi is needed to terminate the merge, if it exists.
    count = (part[-1] + 2 - lo + BATCH - 1) // BATCH
    stop = min(PRODUCER_END, lo + BATCH * count)
    return bounds(lo, lo+1) + bounds(PRODUCER, PRODUCER_END) + scan(lo, stop)


def cursor(rows):
    """Suppress adjacent repeats, which cannot affect the local memo."""
    out = []
    for base in range(0, len(rows), CURSOR):
        previous = None
        for row in rows[base:base+CURSOR]:
            if row != previous:
                for block in bounds(row, row+1):
                    if not out or out[-1] != block:
                        out.append(block)
                previous = row
    return out


def path(n, descents):
    # Query contains no pushed range. Only the whole-table hash case applies.
    if n >= 4096 and descents == 0 and COUNTRIES <= 20*n:
        return "merge"
    if n >= 1024 and COUNTRIES <= min(2*n, 1 << 24):
        return "hash"
    if n >= 16384 and descents > n//64:
        return "sorted-cursor"
    return "cursor"


def describe(events):
    counts = Counter(b % SHARDS for b in set(events))
    return dict(visits=len(events), distinct=sum(counts.values()),
                shards=[counts[k] for k in range(SHARDS)],
                digest=sha256("".join(f"{b}\n" for b in events).encode()).hexdigest())


def streams():
    """Build the old prior, ordered producer join and changed terminal access path."""
    maker_pos = [COUNTRY + ordinal(i, MAKERS) for i in range(MAKERS)]
    programs, geometry = {}, {}
    for case in ("types4", "feature3"):
        target = case == "feature3"
        if target:
            features = residues(3)
            ids = [base + r for base in range(0, PRODUCTS, 40) for r in features]
        else:
            ids = [1000 * bucket + i for bucket in range(PRODUCTS // 1000)
                   if bucket % 80 in (0, 20, 40, 60) for i in range(1000)]
        ids.sort(key=lambda i: str(i) + ">")
        products = [PRODUCER + ordinal(i, PRODUCTS) for i in ids]
        makers = [maker_pos[(7*i+1) % MAKERS] for i in ids]
        n = len(products)
        assert n == (66000 if target else 44000)
        assert all(a < b for a, b in zip(products, products[1:]))
        assert n >= 4096 and PRODUCTS <= 20*n
        falls = sum(a > b for a, b in zip(makers, makers[1:]))
        country_path = path(n, falls)
        assert country_path == ("hash" if target else "cursor")
        direct, fenced, windows = [], [], []
        for offset in range(0, n, MERGE):
            part = products[offset:offset+MERGE]
            direct.extend(positioned(part))
            window = dict(n=len(part), lo=part[0], hi=part[-1])
            if not target:
                keep = sorted({block for r in part for block in bounds(r, r+1)})
                span = (part[-1]+1)//BLOCK - part[0]//BLOCK + 1
                assert 4 <= span <= 4096 and 2*len(keep) <= span
                window.update(span=span, selected=len(keep))
                fenced.extend(keep)
            windows.append(window)

        # A long POS seed replaces all eight caller memo entries. The type
        # seed is itself a full PSO scan. Bound-subject estimates use SPO.
        seed = None if target else bounds(TYPE, COUNTRY) + scan(TYPE, COUNTRY)
        # Count and scan on the same caller touch identical country bounds.
        # Repeating the two immediately has no net memo or shared effect.
        country = scan(COUNTRY, COUNTRY_END) if target else cursor(makers)
        country_thread = CALLER if target else WORKER
        details = dict(products=n, unique_makers=len(set(makers)), descents=falls,
                       country_path=country_path, windows=windows, country=describe(country))
        if target:
            details.update(residues=features)
        for policy, payload in ([("O", direct)] if target else [("O", direct), ("F", fenced)]):
            plan = [(CALLER, "seed", seed),
                    (CALLER, "producer_bounds", bounds(PRODUCER, PRODUCER_END)),
                    (WORKER, "producer", payload),
                    (CALLER, "country_bounds", bounds(COUNTRY, COUNTRY_END)),
                    (country_thread, "country", country)]
            programs[case, policy] = plan
            full = [b for _, _, blocks in plan for b in blocks or ()]
            details[policy] = dict(producer=describe(payload), whole=describe(full))
            if target:
                programs[case, "cursor_control"] = plan[:-1] + [(WORKER, "country", cursor(sorted(makers)))]
        geometry[case] = details
    return programs, geometry


def slots(mib):
    return (mib << 20) // (8 * SHARDS * BLOCK * 24)


class Ring:
    """One decoded-cache shard, represented by fixed slots and a circular hand."""
    def __init__(self, capacity):
        self.keys = [None] * capacity
        self.bits = bytearray(capacity)
        self.position = {}
        self.hand = 0

    def touch(self, block):
        if block in self.position:
            self.bits[self.position[block]] = 1
            return True, False
        while self.bits[self.hand]:
            self.bits[self.hand] = 0
            self.hand = (self.hand + 1) % len(self.keys)
        old = self.keys[self.hand]
        if old is not None:
            del self.position[old]
        self.keys[self.hand] = block
        self.position[block] = self.hand
        self.bits[self.hand] = 1
        self.hand = (self.hand + 1) % len(self.keys)
        return False, old is not None


def local(entries, block):
    try:
        i = entries.index(block)
    except ValueError:
        entries[1:] = entries[:-1]
        entries[0] = block
        return False
    entries[i], entries[0] = entries[0], entries[i]
    return True


def total(*counts):
    return tuple(map(sum, zip(*counts, strict=True)))


def run(programs, mib, arm, variant="primary"):
    assert mib in CAPS and arm in ARMS
    shared = [Ring(slots(mib)) for _ in range(SHARDS)]
    memo = [[None] * MEMO for _ in range(2)]
    results, traffic, partition = {}, [], []
    for role in SINGLES:
        case, policy = ("types4", arm[0]) if role == "prior" else ("feature3", arm[1])
        if role != "prior" and variant == "cursor_control":
            policy = variant
        if variant == "reset_worker":
            memo[WORKER] = [None] * MEMO
        counts = (0,) * len(METRICS)
        present = {b for shard in shared for b in shard.position}
        accessed, missed = set(), set()
        for thread, stage, events in programs[case, policy]:
            tls = memo[CALLER if variant == "one_memo" else thread]
            if events is None:
                tls[:] = [None] * MEMO
                continue
            if stage.endswith("_bounds") and variant == "spo_estimates":
                local(tls, (stage, 0))
                local(tls, (stage, 1))
            if case == "feature3" and stage == "country_bounds" and variant == "both_bounds":
                events = events * 2
            hits = misses = evicted = 0
            for block in events:
                if local(tls, block):
                    continue
                accessed.add(block)
                hit, victim = shared[block % SHARDS].touch(block)
                if hit:
                    hits += 1
                else:
                    missed.add(block)
                    misses += 1
                evicted += victim
            delta = (hits, misses, misses, evicted)
            traffic.append((mib, arm, role, stage, *delta))
            counts = total(counts, delta)
        occupied = sum(len(s.position) for s in shared)
        assert occupied == len(present) + counts[1] - counts[3] == slots(mib) * SHARDS
        results[role] = counts
        if role != "prior":
            absent = accessed - present
            lost = missed & present
            reloads = counts[1] - len(missed)
            assert absent <= missed and len(absent) + len(lost) + reloads == counts[1]
            partition.append((mib, arm, role, len(accessed), len(accessed & present),
                              len(absent), len(lost), reloads, counts[1]))
    results["prior_target"] = total(results["prior"], results["target"])
    results["all"] = total(results["prior_target"], results["repeat"])
    return results, traffic, partition


def tsv(header, rows):
    return "".join("\t".join(map(str, row)) + "\n" for row in [header, *rows]).encode()


def render():
    plans, geometry = streams()
    predictions, traffic, partition, sensitivity = [], [], [], []
    for mib in CAPS:
        cells = {}
        for arm in ARMS:
            counts, stages, split = run(plans, mib, arm)
            cells[arm] = counts
            traffic.extend(stages)
            partition.extend(split)
            for variant in ("spo_estimates", "both_bounds", "cursor_control", "reset_worker", "one_memo"):
                other = run(plans, mib, arm, variant)[0]
                if variant in ("spo_estimates", "both_bounds"):
                    assert counts == other
                for role in SINGLES:
                    delta = tuple(a-b for a,b in zip(other[role], counts[role], strict=True))
                    if any(delta):
                        sensitivity.append((variant, mib, arm, role, *delta))
        for role in cells["OO"]:
            for i, metric in enumerate(METRICS):
                off, fence = (cells[arm][role][i] for arm in ARMS)
                predictions.append((mib, "heldout", role, metric, off, fence, fence-off))
    rows = [(phase, *row) for phase in PHASES for row in predictions]
    assert len(rows) == 120
    return {
        "predictions.tsv": tsv(HEADER, rows),
        "stages.tsv": tsv(("cache_mb", "arm", "role", "stage", *METRICS), traffic),
        "partition.tsv": tsv(("cache_mb", "arm", "role", "distinct", "resident", "absent",
                             "resident_missed", "reloads", "misses"), partition),
        "sensitivity.tsv": tsv(("variant", "cache_mb", "arm", "role",
                                 *("delta_" + m for m in METRICS)), sensitivity),
        "geometry.json": (json.dumps(geometry, sort_keys=True, indent=2) + "\n").encode(),
    }


if __name__ == "__main__":
    assert __debug__ and (len(sys.argv) == 1 or sys.argv[1:] == ["--emit"])
    for name, data in render().items():
        if len(sys.argv) == 2:
            with (ROOT/name).open("xb") as output:
                output.write(data)
        else:
            assert (ROOT/name).read_bytes() == data, name
    print("120 exact conditional forecasts. Two phases, three capacities, heldout, four metrics.")
