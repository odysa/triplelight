"""Replay the lane budget from size frequencies, optionally checking the source receipts."""

from collections import Counter
from pathlib import Path
import csv
import hashlib
import io
import json
import sys

HERE = Path(__file__).resolve().parent
ROWS = 1_253_567_798
FRAMES = 8_604
COARSE = 4_814_939_928
IMAGE_PIN = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
PACK_PIN = "dd9e6fc51619d6d13502259d0d70d0575366897d8d50968dbe98717682543001"
SIZE_PIN = "5145814dee6cffbb5c08d379a6c780c7a99944363d7f76dadc7dafe18592108c"
CAP = ROWS * 4 - COARSE
T = 14


def div(n, d):
    return (n + d - 1) // d


def aligned(bits):
    return 8 * div(bits, 64)


def directory(frames, lanes):
    return 128 + 8 * (frames + 1) + aligned(32 * (lanes + 1))


def chunks(n, markers, pivots, grid=512):
    cost = Counter()
    if n <= T:
        return cost
    cost["headers"] += 16
    if markers:
        cost["landmark_lows"] += aligned(4 * markers)
        cost["landmark_highs"] += aligned(markers + div(n, 16))
        cost["landmark_prefix"] += aligned(16 * (div(n, grid) - 1))
        cost["previous"] += aligned(markers * (markers - 1).bit_length())
    if pivots:
        words = div(n, 15 * 16)
        cost["pivot_nibbles"] += words * 8
        while words > 1:
            words = div(words, 64)
            cost["successor"] += words * 8
    return cost


def limit(n):
    return sum(chunks(n, div(n, T), True).values())


def source(root):
    def read(name, wanted):
        p = root / name
        assert p.stat().st_size < 1 << 20
        raw = p.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == wanted
        return raw.decode()

    storage = json.loads(read("storage.json", SIZE_PIN))
    rows = list(csv.DictReader(io.StringIO(read("pack.tsv", PACK_PIN)), delimiter="\t"))
    assert len(rows) == storage["frames"] == FRAMES
    assert (
        sum(int(r["actual"]) for r in rows) + 32 * (1 + len(rows))
        == storage["bytes"]
        == COARSE
    )
    assert sum(int(r["n"]) for r in rows) == storage["triples"] == ROWS
    freq = Counter()
    for row in rows:
        if row["mode"] == "I":
            n, b = int(row["n"]), int(row["b"])
            assert aligned(n * b) == int(row["main"])
            for start in range(0, n, 1 << b):
                freq[(b, min(1 << b, n - start))] += 1
    assert (
        sum(size * k for (_, size), k in freq.items())
        == storage["modes"]["I"]["triples"]
    )
    return "width\tlength\tlanes\n" + "".join(
        f"{b}\t{n}\t{k}\n" for (b, n), k in sorted(freq.items())
    )


def control(n, stride):
    # Worst number of per-cycle landmarks. Every pair costs stride+1
    # positions. An odd singleton past the last pair costs stride more.
    pairs, rem = divmod(n, stride + 1)
    return 2 * pairs + int(rem == stride and pairs > 0)


def locality(geometry, page):
    # Header pinned in memory. One aligned u64 for frame base, one u32
    # for lane start. The lane header derives remaining widths and extent.
    certified = zero = bound = full = peak = 0
    for (b, n), lanes in geometry.items():
        payload = aligned(n * b)
        lo = div(payload, page)
        hi = div(payload + page - 8, page)
        # A b-bit field fits one page when b divides 64, two otherwise.
        hops = min(n, T)
        pages = min(hi, hops * (1 if 64 % b == 0 else 2))
        extra = limit(n)
        nav = 2 + (div(extra + page - 8, page) if extra else 0)
        if pages + nav < lo:
            certified += n * lanes
        if pages < lo:
            zero += n * lanes
        full = max(full, hi)
        peak = max(peak, pages + nav)
        bound = max(bound, min(hi, pages + nav))
    return dict(
        slots_in_lanes_beating_full_scan_cold=certified,
        slots_in_lanes_beating_full_scan_cached=zero,
        point_pages_upper=peak,
        whole_lane_pages_upper=full,
        fallback_pages_upper=bound,
    )


def report(freq, geometry):
    nlanes = sum(freq.values())
    total = sum(n * k for n, k in freq.items())
    assert nlanes == 30673 and total == 937257820
    fixed = directory(FRAMES, nlanes)
    fields = Counter(directory=fixed)
    for n, k in freq.items():
        for name, v in chunks(n, div(n, T), True).items():
            fields[name] += v * k
    worst = sum(fields.values())
    baseline = {}
    for stride in [14, 15, 18, 20, 21, 22, 23, 24]:
        gross = fixed
        for n, k in freq.items():
            m = control(n, stride)
            assert m <= 65535
            gross += sum(chunks(n, m, False).values()) * k
        baseline[str(stride)] = gross
    assert worst <= CAP
    return dict(
        rows=ROWS,
        lanes=nlanes,
        slots=total,
        measured=COARSE,
        available=CAP,
        geometry_max=max(freq),
        components=fields,
        locality={str(p): locality(geometry, p) for p in (4096, 16384)},
        woven_upper=worst,
        numeric_upper=COARSE + worst,
        free_after=CAP - worst,
        independent_cycle_upper=baseline,
    )


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit("usage: budget.py [directory-containing-pack-and-storage]")
    text = (HERE / "geometry.tsv").read_text()
    if len(sys.argv) == 2:
        assert source(Path(sys.argv[1])) == text
    freq = Counter()
    geometry = Counter()
    for r in csv.DictReader(io.StringIO(text), delimiter="\t"):
        b, n, k = [int(r[x]) for x in ("width", "length", "lanes")]
        assert 9 <= b <= 19 and 1 <= n <= 1 << b and k > 0
        freq[n] += k
        geometry[b, n] += k
    print(json.dumps(report(freq, geometry), sort_keys=True, indent=2))
